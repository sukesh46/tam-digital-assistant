"""Job request validation — layers (a) shape and (b) portfolio (v2 §8)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from agent.pipeline.reports import DEFAULT_REPORT_TYPE, normalize_report_type
from backend.api.portfolio import CustomerRef
from config.settings import load_settings

_ACCOUNT_RE = re.compile(r"^\d{12}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


class ValidationError(Exception):
    def __init__(
        self,
        message: str,
        *,
        http_status: int = 400,
        offending_ids: list[str] | None = None,
        code: str = "validation_error",
    ) -> None:
        super().__init__(message)
        self.http_status = http_status
        self.offending_ids = offending_ids or []
        self.code = code


def _parse_period_bound(value: str, *, is_end: bool) -> date:
    """Accept YYYY-MM or YYYY-MM-DD. End month is inclusive → exclusive day-1 next month."""
    raw = (value or "").strip()
    if _MONTH_RE.match(raw):
        y, m = int(raw[:4]), int(raw[5:7])
        if is_end:
            m += 1
            if m > 12:
                m = 1
                y += 1
        return date(y, m, 1)
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValidationError("period must be YYYY-MM or YYYY-MM-DD") from exc


def validate_job_payload(
    *,
    customer_id: str,
    management_id: str | None,
    member_account_ids: list[str],
    period_start: str,
    period_end: str,
    customer_name: str,
    customers: list[CustomerRef],
    max_accounts: int | None = None,
    max_months: int | None = None,
    report_type: str | None = None,
) -> dict[str, Any]:
    """Layers (a)+(b). Raises ValidationError with http_status 400 or 403."""
    settings = load_settings()
    max_accounts = (
        max_accounts
        if max_accounts is not None
        else settings.MAX_ACCOUNTS_PER_JOB
    )
    max_months = max_months if max_months is not None else settings.MAX_MONTHS

    try:
        resolved_report_type = normalize_report_type(report_type)
    except ValueError:
        raise ValidationError(
            f"report_type must be 'sbr' or 'qbr' (default '{DEFAULT_REPORT_TYPE}')",
            http_status=400,
            code="invalid_report_type",
        ) from None

    # --- portfolio customer (b, first) ---
    by_id = {c.customer_id: c for c in customers}
    if customer_id not in by_id:
        raise ValidationError(
            f"customer_id not in portfolio: {customer_id}",
            http_status=403,
            code="customer_not_in_portfolio",
        )
    customer = by_id[customer_id]

    mgmt = (management_id or "").strip() or None
    members = [str(a).strip() for a in (member_account_ids or [])]

    # --- empty / mode resolution ---
    if not mgmt and not members:
        raise ValidationError(
            "Select at least one account.",
            http_status=400,
            code="no_accounts",
        )
    if mgmt and not members:
        raise ValidationError(
            "Add at least one member account, or clear the management account field.",
            http_status=400,
            code="management_only",
        )

    mode = 1 if mgmt else 2

    # --- shape (a) ---
    if mgmt and not _ACCOUNT_RE.match(mgmt):
        raise ValidationError(
            "management account ID must be 12 digits",
            http_status=400,
            offending_ids=[mgmt],
            code="bad_management_id",
        )
    if len(members) > max_accounts:
        raise ValidationError(
            f"at most {max_accounts} member account IDs are allowed "
            f"(MAX_ACCOUNTS_PER_JOB)",
            http_status=400,
            code="too_many_members",
        )
    if len(set(members)) != len(members):
        raise ValidationError(
            "duplicate member account IDs are not allowed",
            http_status=400,
            code="duplicate_members",
        )
    for aid in members:
        if not _ACCOUNT_RE.match(aid):
            raise ValidationError(
                "account IDs must be 12 digits",
                http_status=400,
                offending_ids=[aid],
                code="bad_member_id",
            )
    if mgmt and mgmt in members:
        # Allowed only when the management account is also reviewed as a member
        # and is listed in member_account_ids for this customer.
        if mgmt not in customer.member_account_ids and mgmt != customer.management_id:
            raise ValidationError(
                "management account cannot also be listed as a member unless it is in the portfolio members list",
                http_status=400,
                offending_ids=[mgmt],
                code="management_member_conflict",
            )

    # --- portfolio (b) ---
    if mode == 1:
        if not customer.management_id:
            raise ValidationError(
                "this customer has no management account in the portfolio; use Mode 2 (members only)",
                http_status=400,
                code="no_management_in_portfolio",
            )
        if mgmt != customer.management_id:
            raise ValidationError(
                f"management account must be {customer.management_id} for this customer",
                http_status=400,
                offending_ids=[mgmt or ""],
                code="management_not_in_portfolio",
            )

    allowed_members = set(customer.member_account_ids)
    outside = [a for a in members if a not in allowed_members]
    if outside:
        # Distinguish "other customer's account" vs unknown
        other_customer_hits = []
        for oid in outside:
            for c in customers:
                if c.customer_id == customer_id:
                    continue
                if oid in c.member_account_ids or oid == c.management_id:
                    other_customer_hits.append(oid)
                    break
        if other_customer_hits:
            raise ValidationError(
                f"member account IDs belong to another customer: {', '.join(other_customer_hits)}",
                http_status=400,
                offending_ids=other_customer_hits,
                code="mixed_customers",
            )
        raise ValidationError(
            f"account IDs outside portfolio: {', '.join(outside)}",
            http_status=403,
            offending_ids=outside,
            code="member_not_in_portfolio",
        )

    name = _CTRL.sub("", (customer_name or "").strip())
    if not name or len(name) > 80:
        raise ValidationError(
            "customer_name must be 1..80 characters",
            http_status=400,
            code="bad_customer_name",
        )

    start = _parse_period_bound(period_start, is_end=False)
    end = _parse_period_bound(period_end, is_end=True)
    if start >= end:
        raise ValidationError("period start must be before end", http_status=400)
    if start.day != 1 or end.day != 1:
        raise ValidationError(
            "period must be month-aligned (start on day 1; end exclusive on day 1)",
            http_status=400,
        )
    today = date.today()
    if start > today:
        raise ValidationError("period must be in the past", http_status=400)
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if months > max_months or months < 1:
        raise ValidationError(
            f"period must span 1..{max_months} months",
            http_status=400,
            code="bad_period_span",
        )

    return {
        "customer_id": customer_id,
        "customer_name": name,
        "mode": mode,
        "management_id": mgmt,
        "member_account_ids": list(members),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "report_type": resolved_report_type,
    }
