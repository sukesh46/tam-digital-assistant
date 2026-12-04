"""Canonical-first multi-account collation (Phase 2).

Merging is concatenation of account-stamped rows (associative, order-independent
for additive metrics). Ratio metrics are never averaged.
"""

from __future__ import annotations

from typing import Any

from agent.pipeline.collectors.registry import PAYER_KEYS, PER_ACCOUNT_KEYS, SOURCE_KEYS
from agent.pipeline.normalise.canonical import build_canonical, empty_tables

# Data-driven ownership (Mode 1 vs Mode 2) — not scattered ifs at call sites.
MODE1_PAYER_SOURCES = frozenset(PAYER_KEYS)
MODE1_MEMBER_SOURCES = frozenset(PER_ACCOUNT_KEYS)
MODE2_MEMBER_SOURCES = frozenset(SOURCE_KEYS)

_TABLE_SORT: dict[str, tuple[str, ...]] = {
    "cost.monthly": ("month", "account_id"),
    "cost.by_service": ("account_id", "service", "month"),
    "cost.by_account": ("account_id", "month"),
    "commitments.series": ("account_id", "metric", "month"),
    "optimization.recs": ("account_id", "recommendation_id", "action"),
    "support.cases": ("account_id", "case_id"),
    "inventory.ec2": ("account_id", "region", "instance_id"),
    "inventory.data": ("account_id", "region", "service", "resource_id"),
    "inventory.ec2_posture": ("account_id", "region", "instance_id"),
    "inventory.rds": ("account_id", "region", "resource_id"),
    "inventory.eks": ("account_id", "region", "name"),
    "inventory.cache": ("account_id", "region", "cluster_id"),
    "network.nat": ("account_id", "region", "nat_id"),
    "network.idle_eip": ("account_id", "region", "allocation_id"),
    "network.lb": ("account_id", "region", "lb_name"),
    "network.open_sg": ("account_id", "region", "sg_id"),
    "security.iam": ("account_id",),
    "security.users": ("account_id", "user"),
    "trusted_advisor.items": ("account_id", "name", "status"),
}


def stamp_and_canonicalise(envelope: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Turn one collect envelope into canonical tables with account_id set."""
    account_id = envelope.get("account_id")
    raw = dict(envelope.get("sources") or {})
    return build_canonical(
        raw,
        account_ids=[str(account_id)] if account_id else [],
        default_account_id=str(account_id) if account_id else None,
    )


def concat_tables(
    many: list[dict[str, list[dict[str, Any]]]],
) -> dict[str, list[dict[str, Any]]]:
    out = empty_tables()
    for tables in many:
        for key, rows in tables.items():
            if key not in out:
                out[key] = []
            out[key].extend(rows or [])
    for key, rows in out.items():
        keys = _TABLE_SORT.get(key, ("account_id",))
        out[key] = sorted(
            rows,
            key=lambda r: tuple(_sort_val(r.get(k)) for k in keys),
        )
    return out


def _sort_val(v: Any) -> str:
    return "" if v is None else str(v)


def _empty_source() -> dict[str, Any]:
    return {
        "status": "error",
        "reason": "No collector output for this source.",
        "how_to_enable": "",
        "data": {},
        "per_account": {},
    }


def _combine_status(parts: list[dict[str, Any]]) -> tuple[str, str, str, dict[str, str]]:
    statuses = [p.get("status") for p in parts]
    status = "ok" if any(s == "ok" for s in statuses) else (statuses[0] or "error")
    per_account: dict[str, str] = {}
    for p in parts:
        per_account.update(p.get("per_account") or {})
    reason = ""
    how = ""
    if status != "ok":
        reason = next((p.get("reason") or "" for p in parts if p.get("reason")), "")
        how = next((p.get("how_to_enable") or "" for p in parts if p.get("how_to_enable")), "")
    else:
        how = next((p.get("how_to_enable") or "" for p in parts if p.get("status") == "ok"), "")
    return status, reason, how, per_account


def _merge_series_sum(
    parts_data: list[dict[str, Any]],
    *,
    path: tuple[str, ...],
) -> dict[str, Any]:
    """Sum numeric series that share the same categories (union of months)."""
    # Collect category union
    cats: list[str] = []
    seen: set[str] = set()
    series_maps: list[dict[str, list[float]]] = []
    for data in parts_data:
        node: Any = data
        for key in path:
            node = (node or {}).get(key) if isinstance(node, dict) else None
        block = node or {}
        for c in block.get("categories") or []:
            cs = str(c)
            if cs not in seen:
                seen.add(cs)
                cats.append(cs)
        series_maps.append(
            {str(k): [float(x or 0) for x in (v or [])] for k, v in (block.get("series") or {}).items()}
        )
    # Categories are YYYY-MM months: always chronological so the result does not
    # depend on the order members were merged in (order independence).
    cats = sorted(cats)

    all_keys: set[str] = set()
    for sm in series_maps:
        all_keys |= set(sm)
    out_series: dict[str, list[float]] = {k: [0.0] * len(cats) for k in all_keys}
    cat_index = {c: i for i, c in enumerate(cats)}
    for data, sm in zip(parts_data, series_maps):
        node = data
        for key in path:
            node = (node or {}).get(key) if isinstance(node, dict) else None
        part_cats = [str(c) for c in ((node or {}).get("categories") or [])]
        for name, values in sm.items():
            for i, val in enumerate(values):
                if i >= len(part_cats):
                    break
                idx = cat_index.get(part_cats[i])
                if idx is not None:
                    out_series[name][idx] += float(val or 0)
    return {"categories": cats, "series": out_series}


def merge_cost_parts(parts: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [p for p in parts if p.get("status") == "ok"]
    if not ok:
        status, reason, how, per_account = _combine_status(parts)
        return {
            "status": status,
            "reason": reason,
            "how_to_enable": how,
            "data": {},
            "per_account": per_account,
        }
    status, reason, how, per_account = _combine_status(parts)
    datas = [p.get("data") or {} for p in ok]
    monthly = _merge_series_sum(datas, path=("monthly",))
    # Ensure Total key
    if "Total" not in monthly["series"] and monthly["categories"]:
        # derive from summing all by_account if needed
        monthly["series"]["Total"] = [0.0] * len(monthly["categories"])
    by_service = _merge_series_sum(datas, path=("by_service_raw",))
    if not by_service["categories"]:
        by_service = _merge_series_sum(datas, path=("by_service",))
    by_account = _merge_series_sum(datas, path=("by_account_raw",))
    truncated = any(bool((p.get("data") or {}).get("truncated")) for p in ok)
    return {
        "status": "ok",
        "reason": "",
        "how_to_enable": how,
        "data": {
            "monthly": monthly,
            "by_service_raw": by_service,
            "by_account_raw": by_account,
            "per_account_status": per_account,
            "truncated": truncated,
        },
        "per_account": per_account,
    }


def _part_account(part: dict[str, Any], index: int, account_ids: list[str] | None) -> str | None:
    """Which account produced this part.

    Order of trust: the explicit ``_account_id`` stamped by the caller, then a
    single-key ``per_account`` map, and only then position (positions are
    unreliable once failed members have been filtered out).
    """
    stamped = part.get("_account_id")
    if stamped:
        return str(stamped)
    pa = part.get("per_account") or {}
    if len(pa) == 1:
        return str(next(iter(pa)))
    if account_ids and index < len(account_ids):
        return str(account_ids[index])
    return None


def merge_ratio_commitments(
    parts: list[dict[str, Any]],
    *,
    account_ids: list[str] | None = None,
) -> dict[str, Any]:
    """SP/RI percentages are not additive — never average (Phase 2)."""
    ok = [p for p in parts if p.get("status") == "ok"]
    if not ok:
        status, reason, how, per_account = _combine_status(parts)
        return {
            "status": status,
            "reason": reason,
            "how_to_enable": how,
            "data": {},
            "per_account": per_account,
        }
    status, reason, how, per_account = _combine_status(parts)
    if len(ok) == 1:
        data = dict(ok[0].get("data") or {})
        data["aggregated"] = True
        data["per_account_series"] = {
            (_part_account(ok[0], 0, account_ids) or "unknown"): {
                "categories": list(data.get("categories") or []),
                "series": dict(data.get("series") or {}),
            }
        }
        return {
            "status": "ok",
            "reason": "",
            "how_to_enable": how,
            "data": data,
            "per_account": per_account,
        }

    # Multiple accounts: keep per-account series; no section-level average.
    per_series: dict[str, Any] = {}
    aids = list(account_ids or [])
    for i, p in enumerate(ok):
        aid = _part_account(p, i, aids) or f"account-{i}"
        d = p.get("data") or {}
        per_series[str(aid)] = {
            "categories": list(d.get("categories") or []),
            "series": dict(d.get("series") or {}),
        }
    return {
        "status": "ok",
        "reason": "",
        "how_to_enable": how,
        "data": {
            "categories": [],
            "series": {},
            "aggregated": False,
            "per_account_series": per_series,
            "per_account_status": per_account,
        },
        "per_account": per_account,
    }


def merge_list_field_parts(
    parts: list[dict[str, Any]],
    *,
    list_keys: tuple[str, ...],
) -> dict[str, Any]:
    ok = [p for p in parts if p.get("status") == "ok"]
    if not ok:
        status, reason, how, per_account = _combine_status(parts)
        return {
            "status": status,
            "reason": reason,
            "how_to_enable": how,
            "data": {},
            "per_account": per_account,
        }
    status, reason, how, per_account = _combine_status(parts)
    data: dict[str, Any] = {}
    for key in list_keys:
        merged: list[Any] = []
        for p in ok:
            merged.extend((p.get("data") or {}).get(key) or [])
        data[key] = merged
    # Carry flags
    if any((p.get("data") or {}).get("definitions_only") for p in ok):
        data["definitions_only"] = True
    if any((p.get("data") or {}).get("truncated") for p in ok):
        data["truncated"] = True
    # Boolean "was this collected" flags: true if any account collected it.
    for flag in ("posture_collected", "network_collected"):
        if any((p.get("data") or {}).get(flag) for p in ok):
            data[flag] = True
    data["per_account_status"] = per_account
    # Optimization: prefer recommendations list; recompute total
    if "recommendations" in list_keys:
        recs = data.get("recommendations") or []
        by_id: dict[str, dict[str, Any]] = {}
        for r in recs:
            rid = str(r.get("recommendationId") or "")
            key = rid or f"anon-{len(by_id)}"
            if rid and key in by_id:
                continue
            by_id[key] = r
        deduped = list(by_id.values())
        data["recommendations"] = deduped
        total = 0.0
        for r in deduped:
            try:
                total += float(r.get("estimatedMonthlySavings") or 0)
            except (TypeError, ValueError):
                pass
        data["total_monthly_savings_usd"] = total
        data["top_raw"] = [
            [
                str(r.get("actionType") or r.get("recommendationId") or "—"),
                str(r.get("currentResourceType") or "—"),
                f"{float(r.get('estimatedMonthlySavings') or 0):.2f}",
            ]
            for r in sorted(
                deduped,
                key=lambda x: float(x.get("estimatedMonthlySavings") or 0),
                reverse=True,
            )
        ]
    elif "top_raw" in list_keys and "recommendations" not in data:
        # Legacy top_raw only — concatenate (dedupe not possible)
        pass
    return {
        "status": "ok",
        "reason": "",
        "how_to_enable": how,
        "data": data,
        "per_account": per_account,
    }


def merge_source_parts(
    key: str,
    parts: list[dict[str, Any]],
    *,
    account_ids: list[str] | None = None,
) -> dict[str, Any]:
    parts = [p for p in parts if p]
    if not parts:
        return _empty_source()
    if len(parts) == 1 and key != "commitments":
        return {k: v for k, v in parts[0].items() if k != "_account_id"}
    if key == "cost":
        return merge_cost_parts(parts)
    if key == "commitments":
        return merge_ratio_commitments(parts, account_ids=account_ids)
    if key == "optimization":
        # Prefer structured recommendations; also merge top_raw for legacy
        has_recs = any((p.get("data") or {}).get("recommendations") for p in parts)
        if has_recs:
            return merge_list_field_parts(parts, list_keys=("recommendations",))
        out = merge_list_field_parts(parts, list_keys=("top_raw",))
        if out.get("status") == "ok":
            total = 0.0
            for row in (out.get("data") or {}).get("top_raw") or []:
                try:
                    total += float(row[2]) if len(row) > 2 else 0.0
                except (TypeError, ValueError):
                    pass
            out["data"]["total_monthly_savings_usd"] = total
        return out
    if key == "inventory":
        return merge_list_field_parts(
            parts,
            list_keys=(
                "ec2_rows",
                "data_rows",
                "arn_refs",
                "ec2_posture",
                "rds_posture",
                "eks_posture",
                "cache_posture",
                "nat_rows",
                "idle_eip_rows",
                "lb_rows",
                "open_sg_rows",
            ),
        )
    if key == "support":
        return merge_list_field_parts(parts, list_keys=("cases",))
    if key == "security":
        return merge_list_field_parts(parts, list_keys=("rows", "users"))
    if key == "trusted_advisor":
        return merge_list_field_parts(parts, list_keys=("items",))
    if key == "cross_account":
        return merge_list_field_parts(parts, list_keys=("refs",))
    # Fallback: first ok data (should not happen for known keys)
    status, reason, how, per_account = _combine_status(parts)
    data = next((p.get("data") or {} for p in parts if p.get("status") == "ok"), {})
    return {
        "status": status,
        "reason": reason,
        "how_to_enable": how,
        "data": data,
        "per_account": per_account,
    }


def _member_part(member: dict[str, Any], key: str) -> dict[str, Any]:
    """Source output for one member, stamped with its account.

    A member that produced nothing for this source is recorded as an explicit
    ``error`` for that account, so the deck can say "N of M accounts could not
    be read" instead of silently omitting it.
    """
    aid = str(member.get("account_id") or "")
    part = (member.get("sources") or {}).get(key)
    if part:
        return {**part, "_account_id": aid}
    reason = "No collector output for this account."
    if member.get("load_error"):
        reason = "Collector output could not be loaded for this account."
    return {
        "status": "error",
        "reason": reason,
        "how_to_enable": "",
        "data": {},
        "per_account": {aid: "error"} if aid else {},
        "_account_id": aid,
    }


def merge_envelopes_in_memory(
    *,
    members: list[dict[str, Any]],
    payer: dict[str, Any] | None,
    sources: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Pure merge used by tests and by merge_envelopes after S3 load.

    ``sources`` limits the merge to what the report collected; a source the report
    does not use is left out entirely (never merged as a per-account error)."""
    wanted = frozenset(SOURCE_KEYS if sources is None else sources)
    member_ids = [str(m.get("account_id") or "") for m in members]
    raw: dict[str, Any] = {}
    if payer and payer.get("sources"):
        for key in MODE1_PAYER_SOURCES & wanted:
            if key in payer["sources"]:
                raw[key] = payer["sources"][key]
        for key in MODE1_MEMBER_SOURCES & wanted:
            parts = [_member_part(m, key) for m in members]
            raw[key] = merge_source_parts(key, parts, account_ids=member_ids)
    else:
        for key in MODE2_MEMBER_SOURCES & wanted:
            parts = [_member_part(m, key) for m in members]
            raw[key] = merge_source_parts(key, parts, account_ids=member_ids)
    return raw
