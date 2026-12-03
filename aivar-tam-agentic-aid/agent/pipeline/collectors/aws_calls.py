"""Shared AWS call helpers: adaptive client factory and safe pagination."""

from __future__ import annotations

import contextvars
import logging
import threading
from collections.abc import Callable
from concurrent.futures import Executor, Future
from dataclasses import dataclass, field
from typing import Any

from botocore.config import Config
from botocore.exceptions import ClientError

from agent.pipeline.collectors import contracts as C
from config.settings import load_settings

log = logging.getLogger(__name__)

# Adaptive retries for every collector client (Phase 1 brief §1.5).
_CLIENT_CONFIG = Config(retries={"mode": "adaptive", "max_attempts": 8})

# Page-size maxima from AWS docs / botocore metadata.
# ASSUMPTION: EC2 DescribeInstances MaxResults allows up to 1000 (docs; model has no max).
_PAGE_SIZE: dict[tuple[str, str], int] = {
    ("ec2", "describe_instances"): 1000,
    ("rds", "describe_db_instances"): 100,
    ("rds", "describe_db_clusters"): 100,
    ("eks", "list_clusters"): 100,
    ("elasticache", "describe_cache_clusters"): 100,
    ("cost-optimization-hub", "list_recommendations"): 1000,
    ("trustedadvisor", "list_recommendations"): 200,
    ("support", "describe_cases"): 100,
    ("savingsplans", "describe_savings_plans"): 1000,
}

# Limit / token parameter names when can_paginate is False.
_MANUAL: dict[tuple[str, str], tuple[str | None, str | None, str | None]] = {
    # (token_in, token_out, limit_key)
    ("ce", "get_savings_plans_coverage"): (
        C.CE_SP_COVERAGE_TOKEN_IN,
        C.CE_SP_COVERAGE_TOKEN_OUT,
        "MaxResults",
    ),
    ("ce", "get_reservation_utilization"): (
        C.CE_RI_UTIL_TOKEN_IN,
        C.CE_RI_UTIL_TOKEN_OUT,
        None,
    ),
    ("ce", "get_cost_and_usage"): (
        C.CE_COST_USAGE_TOKEN_IN,
        C.CE_COST_USAGE_TOKEN_OUT,
        None,
    ),
    ("ce", "get_dimension_values"): ("NextPageToken", "NextPageToken", "MaxResults"),
    ("savingsplans", "describe_savings_plans"): (
        C.SP_DESCRIBE_TOKEN_IN,
        C.SP_DESCRIBE_TOKEN_OUT,
        "maxResults",
    ),
}

_THROTTLE_CODES = frozenset(
    {
        "ThrottlingException",
        "TooManyRequestsException",
        "Throttling",
        "LimitExceededException",
        "RequestLimitExceeded",
    }
)


@dataclass
class CallStats:
    """Per-task AWS call counters (shared across the task's helper threads)."""

    pages: int = 0
    throttles: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    def add(self, *, pages: int = 0, throttles: int = 0) -> None:
        with self._lock:
            self.pages += pages
            self.throttles += throttles


_STATS: contextvars.ContextVar[CallStats | None] = contextvars.ContextVar(
    "collector_call_stats", default=None
)


def begin_call_stats() -> tuple[CallStats, contextvars.Token]:
    stats = CallStats()
    return stats, _STATS.set(stats)


def end_call_stats(token: contextvars.Token) -> None:
    _STATS.reset(token)


def record_pages(*, pages: int = 1) -> None:
    stats = _STATS.get()
    if stats is not None:
        stats.add(pages=pages)


def record_throttle() -> None:
    stats = _STATS.get()
    if stats is not None:
        stats.add(throttles=1)


def current_throttles() -> int:
    stats = _STATS.get()
    return stats.throttles if stats is not None else 0


def is_throttle_code(code: str | None) -> bool:
    return bool(code) and code in _THROTTLE_CODES


def submit_with_context(pool: Executor, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future:
    """Submit to a helper pool so the task's call stats follow the work."""
    ctx = contextvars.copy_context()
    return pool.submit(ctx.run, lambda: fn(*args, **kwargs))


@dataclass
class PagedResult:
    items: list[Any] = field(default_factory=list)
    pages: int = 0
    truncated: bool = False
    throttled: bool = False


def make_client(session: Any, service_name: str, *, region_name: str) -> Any:
    """One client factory for every collector — adaptive retries, max_attempts=8."""
    return session.client(
        service_name,
        region_name=region_name,
        config=_CLIENT_CONFIG,
    )


def default_page_size(service: str, op: str) -> int | None:
    return _PAGE_SIZE.get((service, op))


def _paginate(
    client: Any,
    op: str,
    *,
    result_key: str,
    page_size: int | None = None,
    max_pages: int | None = None,
    token_in: str | None = None,
    token_out: str | None = None,
    **kwargs: Any,
) -> PagedResult:
    """Paginate an AWS list/describe call.

    Prefers ``client.get_paginator`` when available; otherwise a manual token loop
    using registry / caller token names. Never truncates silently — sets
    ``truncated=True`` when ``COLLECT_MAX_PAGES`` (or ``max_pages``) is hit.
    """
    settings = load_settings()
    bound = max_pages if max_pages is not None else settings.COLLECT_MAX_PAGES
    service = getattr(getattr(client, "meta", None), "service_model", None)
    service_name = getattr(service, "service_name", "") or ""

    # Never pass MaxResults together with an ID list on EC2.
    if op == "describe_instances" and kwargs.get("InstanceIds"):
        if "MaxResults" in kwargs or page_size is not None:
            raise ValueError(
                "InvalidParameterCombination: do not pass MaxResults with InstanceIds"
            )

    size = page_size if page_size is not None else default_page_size(service_name, op)
    items: list[Any] = []
    pages = 0
    truncated = False
    throttled = False

    if client.can_paginate(op):
        paginator = client.get_paginator(op)
        pagination_config: dict[str, Any] = {"MaxItems": None}
        if size is not None:
            pagination_config["PageSize"] = size
        try:
            for page in paginator.paginate(PaginationConfig=pagination_config, **kwargs):
                pages += 1
                chunk = page.get(result_key) or []
                if isinstance(chunk, list):
                    items.extend(chunk)
                else:
                    items.append(chunk)
                if pages >= bound:
                    truncated = True
                    log.warning(
                        "paginate_truncated service=%s op=%s pages=%s max_pages=%s",
                        service_name,
                        op,
                        pages,
                        bound,
                    )
                    break
        except ClientError as exc:
            code = ((exc.response or {}).get("Error") or {}).get("Code")
            if code in _THROTTLE_CODES:
                throttled = True
            raise
        return PagedResult(
            items=items, pages=pages, truncated=truncated, throttled=throttled
        )

    # Manual loop — token names from args or _MANUAL registry.
    tin, tout, limit_key = _MANUAL.get((service_name, op), (None, None, None))
    tin = token_in if token_in is not None else tin
    tout = token_out if token_out is not None else tout

    if tin is None and tout is None:
        # Single-shot call (no pagination in the model).
        try:
            resp = getattr(client, op)(**kwargs)
        except ClientError as exc:
            code = ((exc.response or {}).get("Error") or {}).get("Code")
            if code in _THROTTLE_CODES:
                throttled = True
            raise
        chunk = resp.get(result_key) or []
        if isinstance(chunk, list):
            items.extend(chunk)
        elif chunk:
            items.append(chunk)
        return PagedResult(items=items, pages=1, truncated=False, throttled=throttled)

    token: str | None = None
    while True:
        call_kwargs = dict(kwargs)
        if size is not None and limit_key:
            call_kwargs.setdefault(limit_key, size)
        if token and tin:
            call_kwargs[tin] = token
        try:
            resp = getattr(client, op)(**call_kwargs)
        except ClientError as exc:
            code = ((exc.response or {}).get("Error") or {}).get("Code")
            if code in _THROTTLE_CODES:
                throttled = True
            raise
        pages += 1
        chunk = resp.get(result_key) or []
        if isinstance(chunk, list):
            items.extend(chunk)
        elif chunk:
            items.append(chunk)
        token = resp.get(tout) if tout else None
        if not token:
            break
        if pages >= bound:
            truncated = True
            log.warning(
                "paginate_truncated service=%s op=%s pages=%s max_pages=%s",
                service_name,
                op,
                pages,
                bound,
            )
            break

    return PagedResult(
        items=items, pages=pages, truncated=truncated, throttled=throttled
    )


def paginate(client: Any, op: str, **kwargs: Any) -> PagedResult:
    """Paginate an AWS list/describe call and record page counts for the task."""
    result = _paginate(client, op, **kwargs)
    record_pages(pages=max(1, result.pages))
    return result
