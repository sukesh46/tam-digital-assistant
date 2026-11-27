"""Merge per-account / payer envelopes into the slide_data raw shape."""

from __future__ import annotations

import json
from typing import Any

import boto3

from config.settings import load_settings


def _get_json(bucket: str, key: str, region: str) -> dict[str, Any]:
    s3 = boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
    )
    obj = s3.get_object(Bucket=bucket, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))


def load_envelope(job_id: str, account_key: str) -> dict[str, Any]:
    settings = load_settings()
    key = f"jobs/{job_id}/raw/{account_key}/envelope.json"
    return _get_json(settings.OUTPUT_BUCKET, key, settings.AWS_REGION)


def merge_envelopes(
    *,
    job_id: str,
    member_ids: list[str],
    management_id: str | None,
) -> dict[str, Any]:
    """Build the collector raw dict expected by build_slide_data."""
    payer = None
    if management_id:
        try:
            payer = load_envelope(job_id, "payer")
        except Exception:  # noqa: BLE001
            payer = None

    members = []
    for aid in member_ids:
        try:
            members.append(load_envelope(job_id, aid))
        except Exception:  # noqa: BLE001
            members.append(
                {
                    "kind": "collect_account",
                    "account_id": aid,
                    "sources": {},
                }
            )

    # Mode 1: payer owns cost/commitments/optimization; members own the rest.
    # Mode 2: first/only member envelope owns all sources (merge if many).
    raw: dict[str, Any] = {}
    if payer and payer.get("sources"):
        for key in ("cost", "commitments", "optimization"):
            if key in payer["sources"]:
                raw[key] = payer["sources"][key]
        for key in ("trusted_advisor", "support", "inventory", "security"):
            raw[key] = _merge_source(members, key)
    else:
        for key in (
            "cost",
            "commitments",
            "optimization",
            "trusted_advisor",
            "support",
            "inventory",
            "security",
        ):
            raw[key] = _merge_source(members, key)
    return raw


def _merge_source(members: list[dict[str, Any]], key: str) -> dict[str, Any]:
    parts = [m.get("sources", {}).get(key) for m in members]
    parts = [p for p in parts if p]
    if not parts:
        return {
            "status": "error",
            "reason": "No collector output for this source.",
            "how_to_enable": "",
            "data": {},
            "per_account": {},
        }
    if len(parts) == 1:
        return parts[0]

    # Prefer first ok; combine per_account maps; keep first data payload.
    statuses = [p.get("status") for p in parts]
    status = "ok" if any(s == "ok" for s in statuses) else statuses[0]
    per_account: dict[str, str] = {}
    for p in parts:
        per_account.update(p.get("per_account") or {})
    data = parts[0].get("data") or {}
    # For inventory/security tables, concatenate rows when present.
    if key in {"inventory", "security"} and isinstance(data, dict):
        data = _concat_tables(parts)
    reason = ""
    if status != "ok":
        reason = next((p.get("reason") or "" for p in parts if p.get("reason")), "")
    return {
        "status": status,
        "reason": reason,
        "how_to_enable": parts[0].get("how_to_enable") or "",
        "data": data,
        "per_account": per_account,
    }


def _concat_tables(parts: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in parts:
        data = p.get("data") or {}
        if not isinstance(data, dict):
            continue
        for section, block in data.items():
            if section == "per_account_status":
                out.setdefault("per_account_status", {}).update(block or {})
                continue
            if not isinstance(block, dict):
                out[section] = block
                continue
            if section not in out:
                out[section] = {
                    "headers": block.get("headers") or [],
                    "rows": list(block.get("rows") or []),
                }
            else:
                out[section]["rows"].extend(block.get("rows") or [])
    return out
