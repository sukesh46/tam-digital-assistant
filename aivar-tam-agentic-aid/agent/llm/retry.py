"""Exponential backoff + jitter; honours Retry-After; 429/5xx/timeouts only."""

from __future__ import annotations

import random
import time
from typing import Callable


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
        return float(retry_after)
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
