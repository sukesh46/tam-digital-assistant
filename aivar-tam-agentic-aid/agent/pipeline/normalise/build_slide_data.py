"""Raw collector envelopes -> slide_data.json (deterministic)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from agent.pipeline.collectors import reasons
from agent.pipeline.normalise.formatters import format_money, format_pct
from agent.pipeline.normalise.schema import Section, SlideData

SOURCE_KEYS = (
    "cost",
    "commitments",
    "optimization",
    "trusted_advisor",
    "support",
    "inventory",
    "security",
)

SOURCE_SCOPE = {
    "cost": "payer",
    "commitments": "payer",
    "optimization": "payer",
    "trusted_advisor": "per-account",
    "support": "per-account",
    "inventory": "per-account",
    "security": "per-account",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _envelope(
    status: str,
    data: dict[str, Any] | None = None,
    *,
    reason: str = "",
    how_to_enable: str = "",
    as_of: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "reason": reason,
        "how_to_enable": how_to_enable,
        "as_of": as_of or _now(),
        "data": data or {},
    }


def _top_n_services(series: dict[str, list[float]], n: int = 5) -> dict[str, list[float]]:
    totals = {k: sum(v) for k, v in series.items()}
    ranked = sorted(totals.keys(), key=lambda k: totals[k], reverse=True)
    top = ranked[:n]
    rest = ranked[n:]
    out: dict[str, list[float]] = {k: list(series[k]) for k in top}
    if rest:
        length = len(next(iter(series.values()))) if series else 0
        other = [0.0] * length
        for k in rest:
            for i, val in enumerate(series[k]):
                other[i] += val
        out["Other"] = other
    return out


def _section_from_raw(raw_section: dict[str, Any] | None) -> dict[str, Any]:
    if not raw_section:
        return _envelope(
            "error",
            reason=reasons.ERROR,
            how_to_enable=reasons.ERROR_HOW,
        )
    status = raw_section.get("status") or "error"
    return _envelope(
        status,
        raw_section.get("data") or {},
        reason=raw_section.get("reason") or "",
        how_to_enable=raw_section.get("how_to_enable") or "",
        as_of=raw_section.get("as_of"),
    )


def _build_cost(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = dict(section.get("data") or {})
    try:
        monthly = data.get("monthly") or {"categories": [], "series": {"Total": []}}
        by_service_raw = data.get("by_service_raw") or data.get("by_service") or {}
        cats = list(by_service_raw.get("categories") or monthly.get("categories") or [])
        series_in = dict(by_service_raw.get("series") or {})
        by_service = {
            "categories": cats,
            "series": _top_n_services(series_in, 5) if series_in else {},
        }
        by_account_raw = data.get("by_account_raw") or {}
        acct_series = by_account_raw.get("series") or {}
        # Aggregate totals per account across months
        totals = {k: sum(v) for k, v in acct_series.items()}
        grand = sum(totals.values()) or 1.0
        rows = []
        for acct, total in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:12]:
            rows.append([acct, format_money(total), format_pct(100.0 * total / grand)])
        data_out = {
            "monthly": monthly,
            "by_service": by_service,
            "by_account": {
                "headers": ["Account", "Spend", "Share"],
                "rows": rows,
            },
        }
        if data.get("per_account_status"):
            data_out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", data_out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001 — malformed -> error section
        return _envelope(
            "error",
            reason=reasons.ERROR,
            how_to_enable=reasons.ERROR_HOW,
            as_of=section.get("as_of"),
        )


def _build_commitments(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        return _envelope(
            "ok",
            {
                "categories": list(data.get("categories") or []),
                "series": dict(data.get("series") or {}),
            },
            as_of=section.get("as_of"),
        )
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_optimization(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        total = float(data.get("total_monthly_savings_usd") or 0)
        top_raw = data.get("top_raw") or []
        rows = []
        for row in top_raw[:12]:
            # action, type, savings float-as-string
            savings = float(row[2]) if len(row) > 2 else 0.0
            rows.append([str(row[0]), str(row[1]), format_money(savings)])
        return _envelope(
            "ok",
            {
                "total_monthly_savings_usd": total,
                "top": {
                    "headers": ["Action", "Resource", "Monthly savings"],
                    "rows": rows,
                },
            },
            as_of=section.get("as_of"),
        )
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_inventory(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        out = {
            "ec2": {
                "headers": ["Account", "Region", "Instance", "Type", "State"],
                "rows": list(data.get("ec2_rows") or [])[:12],
            },
            "data_k8s": {
                "headers": ["Account", "Region", "Service", "Id", "Detail"],
                "rows": list(data.get("data_rows") or [])[:12],
            },
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_trusted_advisor(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        items = data.get("items") or []
        categories = ["Cost", "Security", "Performance", "Fault tolerance", "Service limits"]
        # Unknown shapes -> zeros; keep structure stable
        series = {
            "OK": [0.0] * len(categories),
            "Warning": [0.0] * len(categories),
            "Error": [0.0] * len(categories),
        }
        flagged = []
        for item in items[:12]:
            name = str(
                item.get("name")
                or item.get("checkName")
                or item.get("recommendationId")
                or "check"
            )
            status = str(item.get("status") or "—")
            flagged.append([name, status])
        out = {
            "by_category": {"categories": categories, "series": series},
            "flagged": {"headers": ["Check", "Status"], "rows": flagged},
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_security(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        out = {
            "iam": {
                "headers": ["Account", "Root MFA", "Root keys", "Password policy", "Users"],
                "rows": list(data.get("rows") or [])[:12],
            }
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_support(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        cases = data.get("cases") or []
        categories = ["account", "billing", "technical", "other"]
        by_cat = {c: 0.0 for c in categories}
        recent = []
        for case in cases:
            cat = str(case.get("categoryCode") or case.get("serviceCode") or "other").lower()
            bucket = "other"
            for c in categories:
                if c in cat:
                    bucket = c
                    break
            by_cat[bucket] += 1.0
            recent.append(
                [
                    str(case.get("displayId") or case.get("caseId") or "—"),
                    str(case.get("subject") or "")[:60],
                    str(case.get("status") or "—"),
                    str(case.get("severityCode") or "—"),
                ]
            )
        out = {
            "by_category": {
                "categories": categories,
                "series": {"Cases": [by_cat[c] for c in categories]},
            },
            "by_severity_month": {"categories": [], "series": {}},
            "recent": {
                "headers": ["Id", "Subject", "Status", "Severity"],
                "rows": recent[:12],
            },
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_executive(
    *,
    cost: dict[str, Any],
    commitments: dict[str, Any],
    sections: dict[str, dict[str, Any]],
    account_ids: list[str],
) -> dict[str, Any]:
    sources_total = 7
    sources_ok = sum(1 for k in SOURCE_KEYS if sections[k]["status"] == "ok")
    total_spend = 0.0
    mom = None
    if cost["status"] == "ok":
        totals = (cost["data"].get("monthly") or {}).get("series", {}).get("Total") or []
        if totals:
            total_spend = float(totals[-1])
            if len(totals) >= 2 and totals[-2]:
                mom = 100.0 * (totals[-1] - totals[-2]) / totals[-2]
    sp_ri = None
    if commitments["status"] == "ok":
        cov = (commitments["data"].get("series") or {}).get("SP coverage %") or []
        if cov:
            sp_ri = float(cov[-1])
    data = {
        "total_spend_usd": total_spend if cost["status"] == "ok" else None,
        "mom_change_pct": mom,
        "sp_ri_coverage_pct": sp_ri,
        "accounts_covered": len(account_ids),
        "sources_ok": sources_ok,
        "sources_total": sources_total,
    }
    status = "ok" if sources_ok > 0 else "insufficient"
    reason = "" if status == "ok" else "Most data sources were unavailable for this review period."
    how = "" if status == "ok" else "Enable Cost Explorer, Support, and optimization services, then re-run."
    return _envelope(status, data, reason=reason, how_to_enable=how)


def _build_coverage(sections: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for key in SOURCE_KEYS:
        sec = sections[key]
        note = sec.get("reason") or (
            "Collected" if sec["status"] == "ok" else sec.get("how_to_enable") or ""
        )
        rows.append(
            {
                "source": key,
                "scope": SOURCE_SCOPE[key],
                "status": sec["status"],
                "note": note,
            }
        )
    return _envelope("ok", {"rows": rows})


def build_slide_data(
    raw: dict[str, Any],
    *,
    customer_name: str,
    account_ids: list[str],
    period_start: str,
    period_end: str,
) -> dict[str, Any]:
    """Convert raw collector output to validated slide_data dict."""
    period_label = f"{period_start[:7]} to {period_end[:7]}"
    base_sections = {k: _section_from_raw(raw.get(k)) for k in SOURCE_KEYS}

    cost = _build_cost(base_sections["cost"])
    commitments = _build_commitments(base_sections["commitments"])
    optimization = _build_optimization(base_sections["optimization"])
    inventory = _build_inventory(base_sections["inventory"])
    trusted_advisor = _build_trusted_advisor(base_sections["trusted_advisor"])
    security = _build_security(base_sections["security"])
    support = _build_support(base_sections["support"])

    built = {
        "cost": cost,
        "commitments": commitments,
        "optimization": optimization,
        "inventory": inventory,
        "trusted_advisor": trusted_advisor,
        "security": security,
        "support": support,
    }
    executive = _build_executive(
        cost=cost,
        commitments=commitments,
        sections=built,
        account_ids=account_ids,
    )
    coverage = _build_coverage(built)

    slide = {
        "meta": {
            "customer": customer_name,
            "period_label": period_label,
            "accounts": list(account_ids),
            "generated_at": _now(),
        },
        "executive": executive,
        "coverage": coverage,
        **built,
    }
    # Validate; on failure convert offending section rather than crash
    try:
        return SlideData.model_validate(slide).model_dump()
    except Exception:  # noqa: BLE001
        # Last resort: mark all non-meta as error — should be rare
        for key in list(built):
            try:
                Section.model_validate(slide[key])
            except Exception:  # noqa: BLE001
                slide[key] = _envelope(
                    "error",
                    reason=reasons.ERROR,
                    how_to_enable=reasons.ERROR_HOW,
                )
        return SlideData.model_validate(slide).model_dump()
