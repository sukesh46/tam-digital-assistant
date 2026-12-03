"""OpenAI-compatible /chat/completions over HTTPS (+ optional Bedrock fallback)."""

from __future__ import annotations

import json
import logging
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any, Callable

from agent.llm.config import LlmConfig, load_llm_config, require_gateway_configured
from agent.llm.models import ModelRole, model_for_role
from agent.llm.retry import parse_retry_after, should_retry, sleep_backoff
from agent.llm.secrets import resolve_api_key
from agent.llm.usage import Timer, log_usage
from config.settings import Settings, load_settings

log = logging.getLogger(__name__)


def extract_chat_completion_text(payload: dict[str, Any]) -> str:
    """Parse an OpenAI-compatible chat.completions JSON body to assistant text."""
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError("gateway response has no choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, dict) and "text" in block:
                parts.append(str(block["text"]))
        return "".join(parts)
    raise RuntimeError("gateway response missing message.content")


def _scrub(exc: BaseException, secret: str) -> str:
    msg = str(exc)
    if secret and secret in msg:
        msg = msg.replace(secret, "***")
    return msg[:800]


def _parse_retry_after(headers: Any) -> float | None:
    try:
        raw = headers.get("Retry-After") if headers else None
    except Exception:  # noqa: BLE001
        return None
    return parse_retry_after(raw)


_TRANSIENT_NETWORK_ERRORS = (TimeoutError, socket.timeout, ConnectionError)


def _is_transient_network_error(exc: BaseException) -> bool:
    """Retry timeouts and connection resets; not DNS or TLS-verification failures,
    which will not heal within a few seconds and only waste the job's time."""
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, (ssl.SSLError, socket.gaierror)):
        return False
    return isinstance(reason, _TRANSIENT_NETWORK_ERRORS)


def chat_completions(
    *,
    cfg: LlmConfig,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    profile: str | None = None,
    region: str = "ap-south-1",
    job_id: str | None = None,
    role: str = "author",
    sleep: Callable[[float], None] | None = None,
    urlopen: Callable[..., Any] | None = None,
) -> str:
    """POST chat/completions with retries. Never logs the API key or content."""
    require_gateway_configured(cfg)
    api_key = resolve_api_key(
        api_key=cfg.api_key,
        secret_arn=cfg.secret_arn,
        region=region,
        profile=profile,
    )
    url = f"{cfg.base_url}/chat/completions"
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    data = json.dumps(body).encode("utf-8")
    opener = urlopen or urllib.request.urlopen
    sleeper = sleep or __import__("time").sleep
    timer = Timer()
    last_err: Exception | None = None

    for attempt in range(cfg.max_attempts):
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with opener(req, timeout=cfg.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
            payload = json.loads(raw)
            text = extract_chat_completion_text(payload)
            usage = payload.get("usage") or {}
            log_usage(
                role=role,
                model=model,
                prompt_version=cfg.prompt_version,
                job_id=job_id,
                latency_ms=timer.ms(),
                outcome="ok",
                tokens_in=usage.get("prompt_tokens"),
                tokens_out=usage.get("completion_tokens"),
                attempt=attempt + 1,
            )
            return text
        except urllib.error.HTTPError as exc:
            detail = _scrub(exc, api_key)
            body_txt = ""
            try:
                body_txt = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:  # noqa: BLE001
                pass
            last_err = RuntimeError(f"LLM HTTP {exc.code}: {detail} {body_txt}")
            if not should_retry(exc.code):
                log_usage(
                    role=role,
                    model=model,
                    prompt_version=cfg.prompt_version,
                    job_id=job_id,
                    latency_ms=timer.ms(),
                    outcome=f"http_{exc.code}",
                    attempt=attempt + 1,
                )
                raise last_err from exc
            if attempt < cfg.max_attempts - 1:
                sleep_backoff(
                    attempt,
                    retry_after=_parse_retry_after(exc.headers),
                    sleep=sleeper,
                )
        except (urllib.error.URLError, *_TRANSIENT_NETWORK_ERRORS) as exc:
            last_err = RuntimeError(f"LLM request failed: {_scrub(exc, api_key)}")
            if not _is_transient_network_error(exc):
                log_usage(
                    role=role,
                    model=model,
                    prompt_version=cfg.prompt_version,
                    job_id=job_id,
                    latency_ms=timer.ms(),
                    outcome="network_error",
                    attempt=attempt + 1,
                )
                raise last_err from exc
            if attempt < cfg.max_attempts - 1:
                sleep_backoff(attempt, sleep=sleeper)
        except json.JSONDecodeError as exc:
            log_usage(
                role=role,
                model=model,
                prompt_version=cfg.prompt_version,
                job_id=job_id,
                latency_ms=timer.ms(),
                outcome="bad_json",
                attempt=attempt + 1,
            )
            raise RuntimeError("LLM returned non-JSON") from exc

    log_usage(
        role=role,
        model=model,
        prompt_version=cfg.prompt_version,
        job_id=job_id,
        latency_ms=timer.ms(),
        outcome="exhausted",
        attempt=cfg.max_attempts,
    )
    assert last_err is not None
    raise last_err


def _bedrock_fenced(
    *,
    settings: Settings,
    system: str,
    user: str,
    profile: str | None,
) -> str:
    """Deprecated snippet-path fallback when MODEL_PROVIDER=bedrock."""
    import boto3

    if profile:
        session = boto3.Session(profile_name=profile, region_name=settings.MODEL_REGION)
    else:
        session = boto3.Session(region_name=settings.MODEL_REGION)
    client = session.client("bedrock-runtime", region_name=settings.MODEL_REGION)
    resp = client.converse(
        modelId=settings.MODEL_ID,
        system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": user}]}],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
    )
    parts = resp["output"]["message"]["content"]
    return "".join(p.get("text", "") for p in parts if "text" in p)


def generate_fenced_python(
    *,
    system: str,
    user: str,
    profile: str | None = None,
    settings: Settings | None = None,
    job_id: str | None = None,
) -> str:
    """Snippet-path entry: gateway when configured, else legacy providers."""
    settings = settings or load_settings()
    cfg = load_llm_config(settings)
    if settings.MODEL_PROVIDER == "litellm" and (
        not settings.LITELLM_BASE_URL or "PLACEHOLDER" in settings.LITELLM_BASE_URL
    ):
        # Keep the historical error surface for transitional LiteLLM deploys.
        if not cfg.base_url or "PLACEHOLDER" in cfg.base_url:
            raise RuntimeError(
                "LITELLM_BASE_URL is required when MODEL_PROVIDER=litellm"
            )
    if settings.MODEL_PROVIDER in {"gateway", "litellm"} and cfg.base_url and (
        "PLACEHOLDER" not in cfg.base_url
    ):
        model = cfg.model_author
        if model.startswith("PLACEHOLDER"):
            # Fall back to LITELLM_MODEL / MODEL_ID for transitional deploys.
            model = settings.LITELLM_MODEL or settings.MODEL_ID
        return chat_completions(
            cfg=cfg,
            model=model,
            system=system,
            user=user,
            temperature=0.2,
            profile=profile,
            region=settings.AWS_REGION,
            job_id=job_id,
            role=ModelRole.AUTHOR.value,
        )
    if settings.MODEL_PROVIDER == "litellm":
        raise RuntimeError(
            "LITELLM_BASE_URL is required when MODEL_PROVIDER=litellm"
        )
    log.info("model_provider=bedrock model=%s", settings.MODEL_ID)
    return _bedrock_fenced(
        settings=settings, system=system, user=user, profile=profile
    )


# Deprecated name kept for secrets shim callers.
def resolve_litellm_api_key(settings: Settings, *, profile: str | None = None) -> str:
    cfg = load_llm_config(settings)
    return resolve_api_key(
        api_key=cfg.api_key or settings.LITELLM_API_KEY,
        secret_arn=cfg.secret_arn or settings.LITELLM_SECRET_ARN,
        region=settings.AWS_REGION,
        profile=profile,
    )
