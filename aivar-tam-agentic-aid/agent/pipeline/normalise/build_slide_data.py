"""Raw collector envelopes -> slide_data.json (deterministic)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from agent.pipeline.collectors import reasons
from agent.pipeline.collectors.registry import SOURCE_KEYS, scope_for
from agent.pipeline.normalise import posture as posture_tables
from agent.pipeline.normalise.canonical import build_canonical
from agent.pipeline.normalise.facts import (
    build_commitment_facts,
    build_cost_facts,
    build_coverage_facts,
    build_cross_account_facts,
    build_inventory_facts,
    build_posture_facts,
    build_optimization_facts,
    build_security_facts,
    build_support_facts,
    build_trusted_advisor_facts,
)
from agent.pipeline.normalise.formatters import format_money, format_pct
from agent.pipeline.normalise.profile import build_profile
from agent.pipeline.normalise.schema import Section, SlideData

SOURCE_SCOPE = {k: scope_for(k) for k in SOURCE_KEYS}

# Presentation caps — tied to renderer page size (profile.ROWS_PER_SLIDE).
# Never applied in collectors; truncated_count records what was omitted.
PRESENTATION_TABLE_ROWS = 12
PRESENTATION_TOP_ACCOUNTS = 12
PRESENTATION_TOP_RECS = 12
PRESENTATION_TOP_SERVICES = 5
PRESENTATION_XREF_GROUPS = 12


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _envelope(
    status: str,
    data: dict[str, Any] | None = None,
    *,
    reason: str = "",
    how_to_enable: str = "",
    as_of: str | None = None,
    facts: list[dict[str, Any]] | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "status": status,
        "reason": reason,
        "how_to_enable": how_to_enable,
        "as_of": as_of or _now(),
        "data": data or {},
        "facts": facts or [],
        "profile": profile,
    }
    return out


def _profile_for_section(section: dict[str, Any]) -> dict[str, Any]:
    data = section.get("data") or {}
    status_ok = section.get("status") == "ok"
    rows: list[Any] = []
    series: dict[str, list[Any]] = {}
    categories: list[Any] = []
    if "by_account" in data:
        rows = list((data.get("by_account") or {}).get("rows") or [])
    if "top" in data:
        rows = list((data.get("top") or {}).get("rows") or [])
    if "recent" in data:
        rows = list((data.get("recent") or {}).get("rows") or [])
    if "ec2" in data:
        rows = list((data.get("ec2") or {}).get("rows") or [])
    if "flagged" in data:
        rows = list((data.get("flagged") or {}).get("rows") or [])
    if "iam" in data:
        rows = list((data.get("iam") or {}).get("rows") or [])
    if "by_destination" in data:
        rows = list((data.get("by_destination") or {}).get("rows") or [])
    if "monthly" in data:
        series = dict((data.get("monthly") or {}).get("series") or {})
        categories = list((data.get("monthly") or {}).get("categories") or [])
    elif "by_service" in data:
        series = dict((data.get("by_service") or {}).get("series") or {})
        categories = list((data.get("by_service") or {}).get("categories") or [])
    elif "series" in data and "categories" in data:
        series = dict(data.get("series") or {})
        categories = list(data.get("categories") or [])
    elif "by_category" in data:
        series = dict((data.get("by_category") or {}).get("series") or {})
        categories = list((data.get("by_category") or {}).get("categories") or [])
    profile = build_profile(
        has_data=status_ok and bool(data),
        rows=rows,
        series=series,
        categories=categories,
    )
    # Prefer explicit presentation truncation from builders.
    extra = int(data.get("_presentation_truncated") or 0)
    if extra:
        profile.truncated_count = max(profile.truncated_count, extra)
    return profile.to_dict()


def _top_n_services(
    series: dict[str, list[float]], n: int = PRESENTATION_TOP_SERVICES
) -> tuple[dict[str, list[float]], int]:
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
    return out, len(rest)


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
        top_series, svc_truncated = (
            _top_n_services(series_in, PRESENTATION_TOP_SERVICES)
            if series_in
            else ({}, 0)
        )
        by_service = {"categories": cats, "series": top_series}
        by_account_raw = data.get("by_account_raw") or {}
        acct_series = by_account_raw.get("series") or {}
        totals = {k: sum(v) for k, v in acct_series.items()}
        grand = sum(totals.values()) or 1.0
        ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
        shown = ranked[:PRESENTATION_TOP_ACCOUNTS]
        acct_truncated = max(0, len(ranked) - len(shown))
        rows = [
            [acct, format_money(total), format_pct(100.0 * total / grand)]
            for acct, total in shown
        ]
        data_out = {
            "monthly": monthly,
            "by_service": by_service,
            "by_account": {
                "headers": ["Account", "Spend", "Share"],
                "rows": rows,
            },
            "_presentation_truncated": svc_truncated + acct_truncated,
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
        out = {
            "categories": list(data.get("categories") or []),
            "series": dict(data.get("series") or {}),
            "aggregated": data.get("aggregated", True),
        }
        if data.get("per_account_series"):
            out["per_account_series"] = data["per_account_series"]
            # Presentation table of latest SP coverage per account
            rows = []
            for aid, block in sorted(data["per_account_series"].items()):
                cov = (block.get("series") or {}).get("SP coverage %") or []
                util = (block.get("series") or {}).get("SP utilization %") or []
                rows.append(
                    [
                        aid,
                        format_pct(float(cov[-1])) if cov else "—",
                        format_pct(float(util[-1])) if util else "—",
                    ]
                )
            out["per_account"] = {
                "headers": ["Account", "SP coverage", "SP utilization"],
                "rows": rows[:PRESENTATION_TABLE_ROWS],
            }
            out["_presentation_truncated"] = max(0, len(rows) - PRESENTATION_TABLE_ROWS)
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _build_optimization(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        total = float(data.get("total_monthly_savings_usd") or 0)
        top_raw = data.get("top_raw") or []
        shown = top_raw[:PRESENTATION_TOP_RECS]
        rows = []
        for row in shown:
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
                "_presentation_truncated": max(0, len(top_raw) - len(shown)),
                "recommendation_count": len(
                    data.get("recommendations") or top_raw
                ),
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
        ec2_all = list(data.get("ec2_rows") or [])
        data_all = list(data.get("data_rows") or [])
        ec2_shown = ec2_all[:PRESENTATION_TABLE_ROWS]
        data_shown = data_all[:PRESENTATION_TABLE_ROWS]
        out = {
            "ec2": {
                "headers": ["Account", "Region", "Instance", "Type", "State"],
                "rows": ec2_shown,
            },
            "data_k8s": {
                "headers": ["Account", "Region", "Service", "Id", "Detail"],
                "rows": data_shown,
            },
            # Full lists for appendix / facts (presentation rows are capped above).
            "ec2_rows": ec2_all,
            "data_rows": data_all,
            "_presentation_truncated": (
                max(0, len(ec2_all) - len(ec2_shown))
                + max(0, len(data_all) - len(data_shown))
            ),
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        if data.get("posture_collected"):
            out["posture_collected"] = True
            out["network_collected"] = bool(data.get("network_collected"))
            out["ec2_posture"] = posture_tables.ec2_posture_table(data.get("ec2_posture") or [])
            out["rds"] = posture_tables.rds_table(data.get("rds_posture") or [])
            out["eks"] = posture_tables.eks_table(data.get("eks_posture") or [])
            out["cache"] = posture_tables.cache_table(data.get("cache_posture") or [])
            if out["network_collected"]:
                out["network"] = posture_tables.network_table(
                    data.get("nat_rows") or [],
                    data.get("idle_eip_rows") or [],
                    data.get("lb_rows") or [],
                    data.get("open_sg_rows") or [],
                )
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
        for item in items[:PRESENTATION_TABLE_ROWS]:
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
            "items": items,
            "definitions_only": bool(data.get("definitions_only")),
            "_presentation_truncated": max(0, len(items) - PRESENTATION_TABLE_ROWS),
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
        all_rows = list(data.get("rows") or [])
        shown = all_rows[:PRESENTATION_TABLE_ROWS]
        out = {
            "iam": {
                "headers": ["Account", "Root MFA", "Root keys", "Password policy", "Users"],
                "rows": shown,
            },
            "rows": all_rows,
            "users": list(data.get("users") or []),
            "_presentation_truncated": max(0, len(all_rows) - len(shown)),
        }
        if data.get("per_account_status"):
            out["per_account_status"] = data["per_account_status"]
        return _envelope("ok", out, as_of=section.get("as_of"))
    except Exception:  # noqa: BLE001
        return _envelope("error", reason=reasons.ERROR, how_to_enable=reasons.ERROR_HOW)


def _group_xref_rows(refs: list[dict[str, Any]]) -> list[list[str]]:
    """Group refs by destination account + kind (never raw item dumps)."""
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for ref in refs:
        dst = str(ref.get("dst_account") or "")
        kind = str(ref.get("kind") or "unknown")
        via = str(ref.get("via") or "")
        key = (dst, kind)
        g = groups.setdefault(key, {"count": 0, "vias": set()})
        g["count"] += 1
        if via:
            g["vias"].add(via)
    ranked = sorted(
        groups.items(),
        key=lambda kv: (-kv[1]["count"], kv[0][0], kv[0][1]),
    )
    rows: list[list[str]] = []
    for (dst, kind), g in ranked:
        vias = ", ".join(sorted(g["vias"]))
        rows.append([dst, kind, str(g["count"]), vias])
    return rows


def _build_cross_account(section: dict[str, Any]) -> dict[str, Any]:
    if section["status"] != "ok":
        return section
    data = section.get("data") or {}
    try:
        refs = [r for r in (data.get("refs") or []) if isinstance(r, dict)]
        grouped = _group_xref_rows(refs)
        shown = grouped[:PRESENTATION_XREF_GROUPS]
        out = {
            "by_destination": {
                "headers": ["Destination account", "Kind", "Links", "Via"],
                "rows": shown,
            },
            "refs": refs,
            "org_list_status": data.get("org_list_status") or "unavailable",
            "_presentation_truncated": max(0, len(grouped) - len(shown)),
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
                "rows": recent[:PRESENTATION_TABLE_ROWS],
            },
            "cases": cases,
            "_presentation_truncated": max(0, len(recent) - PRESENTATION_TABLE_ROWS),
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
    sources: tuple[str, ...] = SOURCE_KEYS,
) -> dict[str, Any]:
    sources_total = len(sources)
    sources_ok = sum(1 for k in sources if sections[k]["status"] == "ok")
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


def _build_coverage(
    sections: dict[str, dict[str, Any]], sources: tuple[str, ...] = SOURCE_KEYS
) -> dict[str, Any]:
    rows = []
    for key in sources:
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



# --- canonical-table adapters ----------------------------------------------------
# Facts are computed from the account-stamped canonical tables, not from the
# presentation-shaped section dicts (which are capped for slide layout).


def _ec2_rows_from(tables: dict[str, list[dict[str, Any]]]) -> list[list[str]]:
    return [
        [r.get("account_id") or "", r.get("region", ""), r.get("instance_id", ""),
         r.get("instance_type", ""), r.get("state", "")]
        for r in tables.get("inventory.ec2", [])
    ]


def _data_rows_from(tables: dict[str, list[dict[str, Any]]]) -> list[list[str]]:
    return [
        [r.get("account_id") or "", r.get("region", ""), r.get("service", ""),
         r.get("resource_id", ""), r.get("detail", "")]
        for r in tables.get("inventory.data", [])
    ]


def _iam_rows_from(tables: dict[str, list[dict[str, Any]]]) -> list[list[str]]:
    return [
        [r.get("account_id") or "", r.get("root_mfa") or "—", r.get("root_keys") or "—",
         r.get("password_policy") or "—", r.get("users") or "—"]
        for r in tables.get("security.iam", [])
    ]


def _cases_from(tables: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [
        {"account_id": r.get("account_id"), "case_id": r.get("case_id"),
         "status": r.get("status"), "severityCode": r.get("severity"),
         "categoryCode": r.get("category")}
        for r in tables.get("support.cases", [])
    ]


def _ta_items_from(tables: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [dict(r) for r in tables.get("trusted_advisor.items", [])]


def _xrefs_from(tables: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    return [dict(r) for r in tables.get("cross_account.refs", [])]


def _optimization_from(
    tables: dict[str, list[dict[str, Any]]],
) -> tuple[Decimal, int, str | None]:
    """(total savings, recommendation count, top action) from deduped recs."""
    recs = tables.get("optimization.recs", [])
    total = sum((r.get("monthly_savings") or Decimal(0) for r in recs), Decimal(0))
    top = max(recs, key=lambda r: r.get("monthly_savings") or Decimal(0), default=None)
    return total, len(recs), (str(top.get("action")) if top and top.get("action") else None)


def build_slide_data(
    raw: dict[str, Any],
    *,
    customer_name: str,
    account_ids: list[str],
    period_start: str,
    period_end: str,
    sources: tuple[str, ...] = SOURCE_KEYS,
) -> dict[str, Any]:
    """Convert raw collector output to validated slide_data dict.

    ``sources`` is what this report collects. Any other source gets a placeholder
    section (the schema needs every key) that is excluded from coverage and counts."""
    period_label = f"{period_start[:7]} to {period_end[:7]}"
    base_sections = {
        k: (
            _section_from_raw(raw.get(k))
            if k in sources
            else _envelope("insufficient", reason="Not part of this review.")
        )
        for k in SOURCE_KEYS
    }

    cost = _build_cost(base_sections["cost"])
    commitments = _build_commitments(base_sections["commitments"])
    optimization = _build_optimization(base_sections["optimization"])
    inventory = _build_inventory(base_sections["inventory"])
    trusted_advisor = _build_trusted_advisor(base_sections["trusted_advisor"])
    security = _build_security(base_sections["security"])
    support = _build_support(base_sections["support"])
    cross_account = _build_cross_account(base_sections["cross_account"])

    built = {
        "cost": cost,
        "commitments": commitments,
        "optimization": optimization,
        "inventory": inventory,
        "trusted_advisor": trusted_advisor,
        "security": security,
        "support": support,
        "cross_account": cross_account,
    }
    executive = _build_executive(
        cost=cost,
        commitments=commitments,
        sections=built,
        account_ids=account_ids,
        sources=sources,
    )
    coverage = _build_coverage(built, sources)

    # Canonical, account-stamped tables drive the list-based facts below.
    try:
        tables = build_canonical(raw, account_ids=account_ids)
    except Exception:  # noqa: BLE001 — malformed raw must not fail the job
        tables = {}

    cost_facts: list[dict[str, Any]] = []
    if cost["status"] == "ok":
        monthly = (cost.get("data") or {}).get("monthly") or {}
        cats = list(monthly.get("categories") or [])
        totals_raw = list((monthly.get("series") or {}).get("Total") or [])
        totals = [Decimal(str(v)) if v is not None else None for v in totals_raw]
        by_svc = ((cost.get("data") or {}).get("by_service") or {}).get("series") or {}
        by_acct_raw = (raw.get("cost") or {}).get("data") or {}
        by_acct = (by_acct_raw.get("by_account_raw") or {}).get("series") or {}
        cost_facts = [
            f.to_dict()
            for f in build_cost_facts(
                monthly_totals=totals,
                months=cats,
                by_service={k: [float(x) for x in v] for k, v in by_svc.items()},
                by_account={k: [float(x) for x in v] for k, v in by_acct.items()},
            )
        ]
    cost["facts"] = cost_facts
    cost["profile"] = _profile_for_section(cost)

    if commitments["status"] == "ok":
        cdata = commitments.get("data") or {}
        commitments["facts"] = [
            f.to_dict()
            for f in build_commitment_facts(
                categories=list(cdata.get("categories") or []),
                series={k: list(v) for k, v in (cdata.get("series") or {}).items()},
                aggregated=bool(cdata.get("aggregated", True)),
                per_account_series=cdata.get("per_account_series"),
            )
        ]
    else:
        commitments["facts"] = []

    if optimization["status"] == "ok":
        total_savings, rec_count, top_action = _optimization_from(tables)
        optimization["facts"] = [
            f.to_dict()
            for f in build_optimization_facts(
                total_savings=total_savings,
                recommendation_count=rec_count,
                top_action=top_action,
            )
        ]
    else:
        optimization["facts"] = []

    if inventory["status"] == "ok":
        inventory_facts = build_inventory_facts(
            ec2_rows=_ec2_rows_from(tables),
            data_rows=_data_rows_from(tables),
        )
        idata = inventory.get("data") or {}
        if idata.get("posture_collected"):
            inventory_facts += build_posture_facts(
                tables, network_collected=bool(idata.get("network_collected"))
            )
        inventory["facts"] = [f.to_dict() for f in inventory_facts]
    else:
        inventory["facts"] = []

    if trusted_advisor["status"] == "ok":
        tdata = trusted_advisor.get("data") or {}
        trusted_advisor["facts"] = [
            f.to_dict()
            for f in build_trusted_advisor_facts(
                items=_ta_items_from(tables),
                definitions_only=bool(tdata.get("definitions_only")),
            )
        ]
    else:
        trusted_advisor["facts"] = []

    if security["status"] == "ok":
        sdata = security.get("data") or {}
        security["facts"] = [
            f.to_dict()
            for f in build_security_facts(iam_rows=_iam_rows_from(tables))
        ]
    else:
        security["facts"] = []

    if support["status"] == "ok":
        support["facts"] = [
            f.to_dict() for f in build_support_facts(cases=_cases_from(tables))
        ]
    else:
        support["facts"] = []

    if cross_account["status"] == "ok":
        cross_account["facts"] = [
            f.to_dict() for f in build_cross_account_facts(refs=_xrefs_from(tables))
        ]
    else:
        cross_account["facts"] = []

    for key, section in built.items():
        section["profile"] = _profile_for_section(section)

    executive["facts"] = cost_facts[:1]
    executive["profile"] = _profile_for_section(executive)

    accounts_ok = sum(
        1
        for aid in account_ids
        if any(
            ((built[k].get("data") or {}).get("per_account_status") or {}).get(aid) == "ok"
            or (built[k].get("per_account") or {}).get(aid) == "ok"
            for k in sources
            if built[k]["status"] == "ok"
        )
    ) or (len(account_ids) if any(built[k]["status"] == "ok" for k in sources) else 0)
    sources_ok = sum(1 for k in sources if built[k]["status"] == "ok")
    coverage["facts"] = [
        f.to_dict()
        for f in build_coverage_facts(
            accounts_ok=accounts_ok,
            accounts_total=len(account_ids),
            sources_ok=sources_ok,
            sources_total=len(sources),
        )
    ]
    coverage["profile"] = build_profile(
        has_data=True,
        rows=list((coverage.get("data") or {}).get("rows") or []),
        series={},
        categories=[],
    ).to_dict()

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
