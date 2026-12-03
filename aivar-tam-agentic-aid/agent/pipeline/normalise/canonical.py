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


def empty_tables() -> dict[str, list[dict[str, Any]]]:
    return {
        "cost.monthly": [],
        "cost.by_service": [],
        "cost.by_account": [],
        "commitments.series": [],
        "optimization.recs": [],
        "support.cases": [],
        "inventory.ec2": [],
        "inventory.data": [],
        "inventory.ec2_posture": [],
        "inventory.rds": [],
        "inventory.eks": [],
        "inventory.cache": [],
        "network.nat": [],
        "network.idle_eip": [],
        "network.lb": [],
        "network.open_sg": [],
        "security.iam": [],
        "security.users": [],
        "trusted_advisor.items": [],
        "cross_account.refs": [],
    }


def build_canonical(
    raw: dict[str, Any],
    *,
    account_ids: list[str],
    default_account_id: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return named tables. Empty lists when a source is not ok.

    ``default_account_id`` stamps rows that would otherwise have a null account
    (per-account envelopes). Payer-scoped cost.by_account keeps the linked
    account id from the series key.
    """
    tables = empty_tables()
    _ = account_ids  # reserved for coverage facts
    stamp = default_account_id

    cost = raw.get("cost") or {}
    if isinstance(cost, dict) and cost.get("status") == "ok":
        data = cost.get("data") if isinstance(cost.get("data"), dict) else {}
        monthly = data.get("monthly") if isinstance(data.get("monthly"), dict) else {}
        cats = list(monthly.get("categories") or [])
        series_map = monthly.get("series") if isinstance(monthly.get("series"), dict) else {}
        totals = list(series_map.get("Total") or [])
        for i, month in enumerate(cats):
            amt = _dec(totals[i]) if i < len(totals) else None
            tables["cost.monthly"].append(
                {"account_id": stamp, "month": str(month), "amount": amt}
            )
        by_svc = data.get("by_service_raw") or data.get("by_service") or {}
        if not isinstance(by_svc, dict):
            by_svc = {}
        svc_cats = list(by_svc.get("categories") or cats)
        for svc, series in (by_svc.get("series") or {}).items() if isinstance(by_svc.get("series"), dict) else []:
            for i, month in enumerate(svc_cats):
                val = series[i] if i < len(series) else None
                tables["cost.by_service"].append(
                    {
                        "account_id": stamp,
                        "month": str(month),
                        "service": str(svc),
                        "amount": _dec(val),
                    }
                )
        by_acct = data.get("by_account_raw") or {}
        if not isinstance(by_acct, dict):
            by_acct = {}
        acct_cats = list(by_acct.get("categories") or cats)
        for acct, series in (by_acct.get("series") or {}).items() if isinstance(by_acct.get("series"), dict) else []:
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
        per_series = data.get("per_account_series") or {}
        if per_series:
            for aid, block in per_series.items():
                cats = list(block.get("categories") or [])
                for name, series in (block.get("series") or {}).items():
                    for i, month in enumerate(cats):
                        val = series[i] if i < len(series) else None
                        tables["commitments.series"].append(
                            {
                                "account_id": str(aid),
                                "month": str(month),
                                "metric": str(name),
                                "value": _dec(val),
                            }
                        )
        else:
            cats = list(data.get("categories") or [])
            for name, series in (data.get("series") or {}).items():
                for i, month in enumerate(cats):
                    val = series[i] if i < len(series) else None
                    tables["commitments.series"].append(
                        {
                            "account_id": stamp,
                            "month": str(month),
                            "metric": str(name),
                            "value": _dec(val),
                        }
                    )

    optimization = raw.get("optimization") or {}
    if optimization.get("status") == "ok":
        data = optimization.get("data") or {}
        recs = data.get("recommendations") or []
        if recs:
            for rec in recs:
                tables["optimization.recs"].append(
                    {
                        "account_id": str(rec.get("accountId") or stamp or "") or stamp,
                        "recommendation_id": str(rec.get("recommendationId") or ""),
                        "action": str(rec.get("actionType") or ""),
                        "resource": str(rec.get("currentResourceType") or ""),
                        "resource_id": str(rec.get("resourceId") or ""),
                        "region": str(rec.get("region") or ""),
                        "monthly_savings": _dec(rec.get("estimatedMonthlySavings")),
                    }
                )
        else:
            for row in data.get("top_raw") or []:
                savings = _dec(row[2]) if len(row) > 2 else None
                tables["optimization.recs"].append(
                    {
                        "account_id": stamp,
                        "recommendation_id": "",
                        "action": str(row[0]) if row else "",
                        "resource": str(row[1]) if len(row) > 1 else "",
                        "resource_id": "",
                        "region": "",
                        "monthly_savings": savings,
                    }
                )

    support = raw.get("support") or {}
    if support.get("status") == "ok":
        for case in (support.get("data") or {}).get("cases") or []:
            tables["support.cases"].append(
                {
                    "account_id": str(case.get("account_id") or stamp or "") or stamp,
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
                    "account_id": str(row[0]) if row else stamp,
                    "region": str(row[1]) if len(row) > 1 else "",
                    "instance_id": str(row[2]) if len(row) > 2 else "",
                    "instance_type": str(row[3]) if len(row) > 3 else "",
                    "state": str(row[4]) if len(row) > 4 else "",
                }
            )
        for row in (inventory.get("data") or {}).get("data_rows") or []:
            tables["inventory.data"].append(
                {
                    "account_id": str(row[0]) if row else stamp,
                    "region": str(row[1]) if len(row) > 1 else "",
                    "service": str(row[2]) if len(row) > 2 else "",
                    "resource_id": str(row[3]) if len(row) > 3 else "",
                    "detail": str(row[4]) if len(row) > 4 else "",
                }
            )

        inv_data = inventory.get("data") or {}
        for key, table in (
            ("ec2_posture", "inventory.ec2_posture"),
            ("rds_posture", "inventory.rds"),
            ("eks_posture", "inventory.eks"),
            ("cache_posture", "inventory.cache"),
            ("nat_rows", "network.nat"),
            ("idle_eip_rows", "network.idle_eip"),
            ("lb_rows", "network.lb"),
            ("open_sg_rows", "network.open_sg"),
        ):
            for rec in inv_data.get(key) or []:
                if isinstance(rec, dict):
                    tables[table].append({**rec, "account_id": rec.get("account_id") or stamp})

    security = raw.get("security") or {}
    if security.get("status") == "ok":
        for row in (security.get("data") or {}).get("rows") or []:
            tables["security.iam"].append(
                {
                    "account_id": str(row[0]) if row else stamp,
                    "root_mfa": str(row[1]) if len(row) > 1 else None,
                    "root_keys": str(row[2]) if len(row) > 2 else None,
                    "password_policy": str(row[3]) if len(row) > 3 else None,
                    "users": str(row[4]) if len(row) > 4 else None,
                }
            )
        for user in (security.get("data") or {}).get("users") or []:
            tables["security.users"].append(
                {
                    "account_id": str(user.get("account_id") or stamp or "") or stamp,
                    "user": str(user.get("user") or ""),
                    "mfa_active": str(user.get("mfa_active") or ""),
                    "access_key_1_active": str(user.get("access_key_1_active") or ""),
                    "access_key_1_last_rotated": str(
                        user.get("access_key_1_last_rotated") or ""
                    ),
                    "password_enabled": str(user.get("password_enabled") or ""),
                }
            )

    ta = raw.get("trusted_advisor") or {}
    if ta.get("status") == "ok":
        definitions_only = bool((ta.get("data") or {}).get("definitions_only"))
        for item in (ta.get("data") or {}).get("items") or []:
            tables["trusted_advisor.items"].append(
                {
                    "account_id": str(item.get("account_id") or stamp or "") or stamp,
                    "name": str(
                        item.get("name")
                        or item.get("checkName")
                        or item.get("recommendationId")
                        or ""
                    ),
                    "status": str(item.get("status") or ""),
                    "pillars": item.get("pillars") or [],
                    "awsServices": item.get("awsServices") or [],
                    "resourcesAggregates": item.get("resourcesAggregates"),
                    "definitions_only": definitions_only,
                }
            )

    xa = raw.get("cross_account") or {}
    if isinstance(xa, dict) and xa.get("status") == "ok":
        for ref in (xa.get("data") or {}).get("refs") or []:
            if not isinstance(ref, dict):
                continue
            tables["cross_account.refs"].append(
                {
                    "account_id": str(ref.get("src_account") or stamp or "") or stamp,
                    "src_account": str(ref.get("src_account") or stamp or "") or stamp,
                    "src_resource": str(ref.get("src_resource") or ""),
                    "dst_account": str(ref.get("dst_account") or ""),
                    "via": str(ref.get("via") or ""),
                    "kind": str(ref.get("kind") or "unknown"),
                    "evidence_ptr": ref.get("evidence_ptr") or {},
                }
            )

    return tables
