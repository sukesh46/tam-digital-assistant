"""Deck-build model providers: Bedrock Converse | LiteLLM (OpenAI-compatible)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from config.settings import Settings, load_settings

log = logging.getLogger(__name__)


def resolve_litellm_api_key(settings: Settings, *, profile: str | None = None) -> str:
    """Return the LiteLLM bearer token from env or Secrets Manager (never logged)."""
    if settings.LITELLM_API_KEY:
        return settings.LITELLM_API_KEY
    arn = (settings.LITELLM_SECRET_ARN or "").strip()
    if not arn:
        raise RuntimeError(
            "MODEL_PROVIDER=litellm requires LITELLM_API_KEY or LITELLM_SECRET_ARN"
        )
    import boto3

    if profile:
        session = boto3.Session(profile_name=profile, region_name=settings.AWS_REGION)
    else:
        session = boto3.Session(region_name=settings.AWS_REGION)
    client = session.client("secretsmanager", region_name=settings.AWS_REGION)
    resp = client.get_secret_value(SecretId=arn)
    raw = resp.get("SecretString") or ""
    if not raw and resp.get("SecretBinary"):
        raw = resp["SecretBinary"].decode("utf-8")
    raw = raw.strip()
    if not raw:
        raise RuntimeError(f"LiteLLM secret {arn} is empty")
    # Allow either a bare token or JSON {"api_key":"..."} / {"LITELLM_API_KEY":"..."}.
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("LiteLLM secret JSON is invalid") from exc
        for key in ("api_key", "LITELLM_API_KEY", "key", "token"):
            if data.get(key):
                return str(data[key])
        raise RuntimeError(
            "LiteLLM secret JSON must include api_key / LITELLM_API_KEY / key / token"
        )
    return raw


def _bedrock_fenced(
    *,
    settings: Settings,
    system: str,
    user: str,
    profile: str | None,
) -> str:
    import boto3

    if profile:
        session = boto3.Session(profile_name=profile, region_name=settings.MODEL_REGION)
    else:
        session = boto3.Session(region_name=settings.MODEL_REGION)
    client = session.client("bedrock-runtime", region_name=settings.MODEL_REGION)
    resp = client.converse(
        modelId=settings.MODEL_ID,
        system=[{"text": system}],
        messages=[
            {
                "role": "user",
                "content": [{"text": user}],
            }
        ],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
    )
    parts = resp["output"]["message"]["content"]
    return "".join(p.get("text", "") for p in parts if "text" in p)


def extract_chat_completion_text(payload: dict[str, Any]) -> str:
    """Parse an OpenAI-compatible chat.completions JSON body to assistant text."""
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError("LiteLLM response has no choices")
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
    raise RuntimeError("LiteLLM response missing message.content")


def _litellm_fenced(
    *,
    settings: Settings,
    system: str,
    user: str,
    profile: str | None,
) -> str:
    if not settings.LITELLM_BASE_URL:
        raise RuntimeError("MODEL_PROVIDER=litellm requires LITELLM_BASE_URL")
    model = settings.LITELLM_MODEL or settings.MODEL_ID
    if not model:
        raise RuntimeError("MODEL_PROVIDER=litellm requires LITELLM_MODEL or MODEL_ID")
    api_key = resolve_litellm_api_key(settings, profile=profile)
    url = f"{settings.LITELLM_BASE_URL.rstrip('/')}/chat/completions"
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": 4096,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:800]
        raise RuntimeError(f"LiteLLM HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"LiteLLM request failed: {exc}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LiteLLM returned non-JSON: {raw[:400]}") from exc
    return extract_chat_completion_text(payload)


def generate_fenced_python(
    *,
    system: str,
    user: str,
    profile: str | None = None,
    settings: Settings | None = None,
) -> str:
    """Ask the configured provider for a reply that should contain fenced python."""
    settings = settings or load_settings()
    if settings.MODEL_PROVIDER == "litellm":
        log.info("model_provider=litellm model=%s", settings.LITELLM_MODEL or settings.MODEL_ID)
        return _litellm_fenced(
            settings=settings, system=system, user=user, profile=profile
        )
    log.info("model_provider=bedrock model=%s", settings.MODEL_ID)
    return _bedrock_fenced(
        settings=settings, system=system, user=user, profile=profile
    )
