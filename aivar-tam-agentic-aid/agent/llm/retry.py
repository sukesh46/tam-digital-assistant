"""Exponential backoff + jitter; honours Retry-After; 429/5xx/timeouts only."""

from __future__ import annotations

import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

RETRY_AFTER_CAP_SECONDS = 30.0


def parse_retry_after(raw: Any) -> float | None:
    """Seconds to wait from a Retry-After header: delta-seconds or an HTTP-date."""
    if raw is None:
        return None
    text = str(raw).strip()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def should_retry(status_code: int | None, *, timed_out: bool = False) -> bool:
    if timed_out:
        return True
    if status_code is None:
        return False
    return status_code == 429 or status_code >= 500


def backoff_seconds(
    attempt: int,
    *,
    retry_after: float | None = None,
    base: float = 0.5,
    cap: float = 30.0,
    rng: Callable[[], float] | None = None,
) -> float:
    """attempt is 0-based. Jitter is full-jitter on the exponential term."""
    if retry_after is not None and retry_after >= 0:
        # Never let a server header stall a job for minutes.
        return min(float(retry_after), RETRY_AFTER_CAP_SECONDS)
    rnd = rng or random.random
    exp = min(cap, base * (2**attempt))
    return exp * rnd()


def sleep_backoff(
    attempt: int,
    *,
    retry_after: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    **kwargs,
) -> float:
    delay = backoff_seconds(attempt, retry_after=retry_after, **kwargs)
    sleep(delay)
    return delay
