"""Request validation for the API Lambda."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

_ACCOUNT_RE = re.compile(r"^\d{12}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def validate_job_request(
    *,
    account_ids: list[str],
    period_start: str,
    period_end: str,
    customer_name: str,
    portfolio_ids: list[str],
) -> dict[str, Any]:
    if not account_ids:
        raise ValueError("at least one account ID is required")
    if len(account_ids) > 20:
        raise ValueError("at most 20 account IDs are allowed")
    if len(set(account_ids)) != len(account_ids):
        raise ValueError("duplicate account IDs are not allowed")
    for aid in account_ids:
        if not _ACCOUNT_RE.match(aid):
            raise ValueError("account IDs must be 12 digits")
    portfolio = set(portfolio_ids)
    outside = [a for a in account_ids if a not in portfolio]
    if outside:
        raise PermissionError(f"account IDs outside portfolio: {', '.join(outside)}")

    name = _CTRL.sub("", (customer_name or "").strip())
    if not name or len(name) > 80:
        raise ValueError("customer_name must be 1..80 characters")

    try:
        start = date.fromisoformat(period_start[:10])
        end = date.fromisoformat(period_end[:10])
    except ValueError as exc:
        raise ValueError("period must be ISO dates") from exc
    if start >= end:
        raise ValueError("period start must be before end")
    if start.day != 1:
        raise ValueError("period must be month-aligned (start on day 1)")
    if end.day != 1:
        raise ValueError("period must be month-aligned (end exclusive on day 1)")
    today = date.today()
    if end > today.replace(day=1) and end > today:
        # allow end as first of current/next month exclusive bound
        pass
    if start > today:
        raise ValueError("period must be in the past")
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > 12 or months < 1:
        raise ValueError("period must span 1..12 months")

    return {
        "account_ids": list(account_ids),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "customer_name": name,
    }


def new_runtime_session_id(job_id: str) -> str:
    """InvokeAgentRuntime requires session id length >= 33."""
    # uuid job_id is 36 chars; prefix to be safe
    sid = f"aivar-{job_id}"
    if len(sid) < 33:
        sid = sid + ("0" * (33 - len(sid)))
    return sid[:100]
