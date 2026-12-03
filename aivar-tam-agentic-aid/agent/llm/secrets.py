"""Secrets Manager read with TTL cache — never log the key."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

log = logging.getLogger(__name__)

_cache: dict[str, tuple[float, str]] = {}
_DEFAULT_TTL = 300.0


def clear_secret_cache() -> None:
    _cache.clear()


def _parse_secret_string(raw: str) -> str:
    raw = raw.strip()
    if not raw:
        raise RuntimeError("LLM gateway secret is empty")
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("LLM gateway secret JSON is invalid") from exc
        for key in ("api_key", "LLM_GATEWAY_API_KEY", "LITELLM_API_KEY", "key", "token"):
            if data.get(key):
                return str(data[key])
        raise RuntimeError(
            "LLM gateway secret JSON must include api_key / key / token"
        )
    return raw


def resolve_api_key(
    *,
    api_key: str,
    secret_arn: str,
    region: str,
    profile: str | None = None,
    ttl_seconds: float = _DEFAULT_TTL,
    now: Callable[[], float] | None = None,
    sm_client: Any | None = None,
) -> str:
    """Return bearer token; cache Secrets Manager reads for ``ttl_seconds``."""
    if api_key and "PLACEHOLDER" not in api_key:
        return api_key
    arn = (secret_arn or "").strip()
    if not arn:
        raise RuntimeError(
            "LLM gateway requires LLM_GATEWAY_API_KEY or LLM_GATEWAY_SECRET_ARN"
        )
    clock = now or time.monotonic
    cached = _cache.get(arn)
    if cached and cached[0] > clock():
        return cached[1]

    if sm_client is None:
        import boto3

        if profile:
            session = boto3.Session(profile_name=profile, region_name=region)
        else:
            session = boto3.Session(region_name=region)
        sm_client = session.client("secretsmanager", region_name=region)

    log.info("llm_secret_fetch arn_suffix=%s", arn[-12:])
    resp = sm_client.get_secret_value(SecretId=arn)
    raw = resp.get("SecretString") or ""
    if not raw and resp.get("SecretBinary"):
        raw = resp["SecretBinary"].decode("utf-8")
    token = _parse_secret_string(raw)
    _cache[arn] = (clock() + ttl_seconds, token)
    return token
