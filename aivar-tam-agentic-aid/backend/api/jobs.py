"""DynamoDB job helpers for the API Lambda."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3

from config.report_catalog import excluded_sources_for, source_totals_for
from config.settings import load_settings


def _table():
    settings = load_settings()
    return boto3.resource("dynamodb", region_name=settings.AWS_REGION).Table(settings.JOBS_TABLE)


def create_job(
    *,
    tam_id: str,
    customer_name: str,
    account_ids: list[str],
    period: dict[str, str],
    report_type: str = "sbr",
    requested_by: str = "",
    mode: int | None = None,
    mode_reason: str | None = None,
    management_id: str | None = None,
) -> str:
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    expires = int((now + timedelta(days=7)).timestamp())
    item = {
        "job_id": job_id,
        "tam_id": tam_id,
        "customer_name": customer_name,
        "account_ids": account_ids,
        "period": period,
        "report_type": report_type,
        "requested_by": requested_by or "",
        "mode": mode if mode is not None else (1 if management_id else 2),
        "mode_reason": mode_reason or "",
        "management_id": management_id or "",
        "status": "queued",
        "stage": "assume_roles",
        "percent": 0,
        "accounts_total": len(account_ids),
        "accounts_done": 0,
        "account_status": {},
        "heartbeat_at": now.isoformat(),
        "created_at": now.isoformat(),
        "expires_at": expires,
        "steps": [],
        "sources": {},
        "sources_excluded": list(excluded_sources_for(report_type)),
        # Known up front so the UI shows exactly the bars this review will fill.
        "source_totals": source_totals_for(
            report_type, member_count=len(account_ids), has_management=bool(management_id)
        ),
        "source_progress": {
            k: {}
            for k in source_totals_for(
                report_type, member_count=len(account_ids), has_management=bool(management_id)
            )
        },
        "events": [],
        "result": {},
        "error": "",
    }
    _table().put_item(Item=item)
    return job_id


def get_job(job_id: str) -> dict[str, Any] | None:
    resp = _table().get_item(Key={"job_id": job_id})
    return resp.get("Item")


def mark_failed(job_id: str, message: str) -> None:
    _table().update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, #e = :e, heartbeat_at = :h",
        ExpressionAttributeNames={"#s": "status", "#e": "error"},
        ExpressionAttributeValues={
            ":s": "failed",
            ":e": message[:500],
            ":h": datetime.now(timezone.utc).isoformat(),
        },
    )


def with_stalled(job: dict[str, Any]) -> dict[str, Any]:
    """Return a copy; if running and heartbeat stale, status becomes stalled (read-only)."""
    out = dict(job)
    if out.get("status") != "running":
        return out
    hb = out.get("heartbeat_at") or ""
    try:
        ts = datetime.fromisoformat(str(hb).replace("Z", "+00:00"))
    except ValueError:
        return out
    if datetime.now(timezone.utc) - ts > timedelta(seconds=180):
        out["status"] = "stalled"
    return out
