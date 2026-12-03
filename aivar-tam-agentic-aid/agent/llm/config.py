"""LLM settings — reads only via config.settings (never getenv here)."""

from __future__ import annotations

from dataclasses import dataclass

from config.settings import Settings, load_settings

# Only Sonnet 5.5 and Haiku 5.5 are approved (aliases TBD).
_APPROVED_MARKERS = ("sonnet-5-5", "sonnet_5_5", "haiku-5-5", "haiku_5_5", "placeholder")


@dataclass(frozen=True)
class LlmConfig:
    base_url: str
    secret_arn: str
    api_key: str  # local/dev only; prefer secret_arn
    model_author: str
    model_light: str
    timeout_seconds: int
    max_attempts: int
    digest_max_chars: int
    authoring_mode: str  # spec | snippets
    prompt_version: str


def _reject_unapproved(name: str, value: str) -> str:
    lower = value.lower()
    if not value:
        return value
    if any(m in lower for m in _APPROVED_MARKERS):
        return value
    # TODO(input-needed): tighten once real aliases are known.
    raise ValueError(
        f"{name}={value!r} is not an approved Sonnet 5.5 / Haiku 5.5 alias "
        "(or PLACEHOLDER). Only those families are allowed."
    )


def _first_real(*values: str) -> str:
    """Prefer the first non-empty value that is not a PLACEHOLDER stub."""
    fallback = ""
    for raw in values:
        v = (raw or "").strip().rstrip("/")
        if not v:
            continue
        if "PLACEHOLDER" in v:
            if not fallback:
                fallback = v
            continue
        return v
    return fallback


def load_llm_config(settings: Settings | None = None) -> LlmConfig:
    s = settings or load_settings()
    # Prefer LLM_*; accept LITELLM_* / MODEL_* as deprecated aliases for one release.
    # Skip PLACEHOLDER stubs so a real LITELLM_BASE_URL wins over the default gateway URL.
    base = _first_real(s.LLM_GATEWAY_BASE_URL, s.AI_GATEWAY_BASE_URL, s.LITELLM_BASE_URL)
    secret = _first_real(s.LLM_GATEWAY_SECRET_ARN, s.LITELLM_SECRET_ARN)
    key = _first_real(s.LLM_GATEWAY_API_KEY, s.AI_GATEWAY_API_KEY, s.LITELLM_API_KEY)
    author = _first_real(s.LLM_MODEL_AUTHOR, s.LITELLM_MODEL) or s.LLM_MODEL_AUTHOR
    light = _first_real(s.LLM_MODEL_LIGHT, s.LLM_MODEL_AUTHOR, s.LITELLM_MODEL) or (
        s.LLM_MODEL_LIGHT or s.LLM_MODEL_AUTHOR
    )
    mode = s.DECK_AUTHORING_MODE
    if mode not in {"spec", "snippets"}:
        raise ValueError(f"DECK_AUTHORING_MODE must be spec|snippets, got {mode!r}")
    return LlmConfig(
        base_url=base,
        secret_arn=secret,
        api_key=key,
        model_author=_reject_unapproved("LLM_MODEL_AUTHOR", author),
        model_light=_reject_unapproved("LLM_MODEL_LIGHT", light),
        timeout_seconds=s.LLM_TIMEOUT_SECONDS,
        max_attempts=s.LLM_MAX_ATTEMPTS,
        digest_max_chars=s.LLM_DIGEST_MAX_CHARS,
        authoring_mode=mode,
        prompt_version=s.LLM_PROMPT_VERSION,
    )


def require_gateway_configured(cfg: LlmConfig) -> None:
    if not cfg.base_url or "PLACEHOLDER" in cfg.base_url:
        raise RuntimeError(
            "LLM gateway selected but LLM_GATEWAY_BASE_URL is unset "
            "(# TODO(input-needed): supply endpoint)"
        )
    if not cfg.api_key and not cfg.secret_arn:
        raise RuntimeError(
            "LLM gateway selected but no API key/secret "
            "(# TODO(input-needed): supply LLM_GATEWAY_SECRET_ARN or key)"
        )
    if "PLACEHOLDER" in (cfg.api_key or ""):
        raise RuntimeError(
            "LLM gateway API key is still a placeholder "
            "(# TODO(input-needed): supply real key via secret)"
        )
