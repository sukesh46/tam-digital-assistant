"""Structured usage logging — never includes prompt or completion text."""

from __future__ import annotations

import logging
import time
from typing import Any

log = logging.getLogger("agent.llm.usage")


def log_usage(
    *,
    role: str,
    model: str,
    prompt_version: str,
    job_id: str | None,
    latency_ms: int,
    outcome: str,
    tokens_in: int | None = None,
    tokens_out: int | None = None,
    attempt: int = 1,
) -> dict[str, Any]:
    record = {
        "role": role,
        "model": model,
        "prompt_version": prompt_version,
        "job_id": job_id or "",
        "latency_ms": latency_ms,
        "outcome": outcome,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "attempt": attempt,
    }
    # Explicitly no content fields.
    log.info(
        "llm_usage role=%s model=%s prompt_version=%s job_id=%s "
        "latency_ms=%s outcome=%s tokens_in=%s tokens_out=%s attempt=%s",
        record["role"],
        record["model"],
        record["prompt_version"],
        record["job_id"],
        record["latency_ms"],
        record["outcome"],
        record["tokens_in"],
        record["tokens_out"],
        record["attempt"],
    )
    return record


class Timer:
    def __init__(self) -> None:
        self._t0 = time.monotonic()

    def ms(self) -> int:
        return int((time.monotonic() - self._t0) * 1000)
