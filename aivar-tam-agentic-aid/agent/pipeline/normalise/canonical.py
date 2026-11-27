"""Raw collector envelopes -> canonical tables (Decimal money, None for missing)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def build_canonical(
    raw: dict[str, Any],
    *,
    account_ids: list[str],
) -> dict[str, list[dict[str, Any]]]:
    """Return named tables. Empty lists when a source is not ok."""
    tables: dict[str, list[dict[str, Any]]] = {
        "cost.monthly": [],
        "cost.by_service": [],
        "cost.by_account": [],
        "commitments.series": [],
        "optimization.recs": [],
        "support.cases": [],
        "inventory.ec2": [],
        "security.iam": [],
        "trusted_advisor.items": [],
    }
    _ = account_ids  # reserved for per-account expansion

    cost = raw.get("cost") or {}
    if cost.get("status") == "ok":
        data = cost.get("data") or {}
        monthly = data.get("monthly") or {}
        cats = list(monthly.get("categories") or [])
        totals = list((monthly.get("series") or {}).get("Total") or [])
        for i, month in enumerate(cats):
            amt = _dec(totals[i]) if i < len(totals) else None
            tables["cost.monthly"].append(
                {"account_id": None, "month": str(month), "amount": amt}
            )
        by_svc = data.get("by_service_raw") or data.get("by_service") or {}
        svc_cats = list(by_svc.get("categories") or cats)
        for svc, series in (by_svc.get("series") or {}).items():
            for i, month in enumerate(svc_cats):
                val = series[i] if i < len(series) else None
                tables["cost.by_service"].append(
                    {
                        "account_id": None,
                        "month": str(month),
                        "service": str(svc),
                        "amount": _dec(val),
                    }
                )
        by_acct = data.get("by_account_raw") or {}
        acct_cats = list(by_acct.get("categories") or cats)
        for acct, series in (by_acct.get("series") or {}).items():
            for i, month in enumerate(acct_cats):
                val = series[i] if i < len(series) else None
                tables["cost.by_account"].append(
                    {
                        "account_id": str(acct),
                        "month": str(month),
                        "amount": _dec(val),
                    }
                )

    commitments = raw.get("commitments") or {}
    if commitments.get("status") == "ok":
        data = commitments.get("data") or {}
        cats = list(data.get("categories") or [])
        for name, series in (data.get("series") or {}).items():
            for i, month in enumerate(cats):
                val = series[i] if i < len(series) else None
                tables["commitments.series"].append(
                    {
                        "account_id": None,
                        "month": str(month),
                        "metric": str(name),
                        "value": _dec(val),
                    }
                )

    optimization = raw.get("optimization") or {}
    if optimization.get("status") == "ok":
        data = optimization.get("data") or {}
        for row in data.get("top_raw") or []:
            savings = _dec(row[2]) if len(row) > 2 else None
            tables["optimization.recs"].append(
                {
                    "account_id": None,
                    "action": str(row[0]) if row else "",
                    "resource": str(row[1]) if len(row) > 1 else "",
                    "monthly_savings": savings,
                }
            )

    support = raw.get("support") or {}
    if support.get("status") == "ok":
        for case in (support.get("data") or {}).get("cases") or []:
            tables["support.cases"].append(
                {
                    "account_id": None,
                    "case_id": str(case.get("displayId") or case.get("caseId") or ""),
                    "subject": str(case.get("subject") or ""),
                    "status": str(case.get("status") or ""),
                    "severity": str(case.get("severityCode") or ""),
                    "category": str(case.get("categoryCode") or ""),
                }
            )

    inventory = raw.get("inventory") or {}
    if inventory.get("status") == "ok":
        for row in (inventory.get("data") or {}).get("ec2_rows") or []:
            tables["inventory.ec2"].append(
                {
                    "account_id": str(row[0]) if row else None,
                    "region": str(row[1]) if len(row) > 1 else "",
                    "instance_id": str(row[2]) if len(row) > 2 else "",
                    "instance_type": str(row[3]) if len(row) > 3 else "",
                    "state": str(row[4]) if len(row) > 4 else "",
                }
            )

    security = raw.get("security") or {}
    if security.get("status") == "ok":
        for row in (security.get("data") or {}).get("rows") or []:
            tables["security.iam"].append(
                {
                    "account_id": str(row[0]) if row else None,
                    "root_mfa": str(row[1]) if len(row) > 1 else None,
                    "root_keys": str(row[2]) if len(row) > 2 else None,
                    "password_policy": str(row[3]) if len(row) > 3 else None,
                    "users": str(row[4]) if len(row) > 4 else None,
                }
            )

    ta = raw.get("trusted_advisor") or {}
    if ta.get("status") == "ok":
        for item in (ta.get("data") or {}).get("items") or []:
            tables["trusted_advisor.items"].append(
                {
                    "account_id": None,
                    "name": str(
                        item.get("name")
                        or item.get("checkName")
                        or item.get("recommendationId")
                        or ""
                    ),
                    "status": str(item.get("status") or ""),
                }
            )

    return tables
