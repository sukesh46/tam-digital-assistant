"""Pure collect units: one account or one payer → S3 raw + status summary."""

from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timezone
from typing import Any

import boto3

from agent.pipeline.collectors.aws_calls import make_client
from agent.pipeline.collectors.commitments import collect_commitments
from agent.pipeline.collectors.cost_explorer import collect_cost
from agent.pipeline.collectors.cost_opt_hub import collect_optimization
from agent.pipeline.collectors.iam_security import collect_security
from agent.pipeline.collectors.inventory import collect_inventory
from agent.pipeline.collectors.support_cases import collect_support
from agent.pipeline.collectors.trusted_advisor import collect_trusted_advisor
from agent.pipeline.execution.types import Task, TaskResult
from agent.pipeline.session_factory import clear_cache, get_session_for
from config.settings import load_settings

log = logging.getLogger(__name__)


def _to_dict(result) -> dict[str, Any]:
    return {
        "status": result.status,
        "reason": result.reason,
        "how_to_enable": result.how_to_enable,
        "data": result.data,
        "per_account": result.per_account,
        "duration_ms": getattr(result, "duration_ms", 0) or 0,
    }


def _put_json(bucket: str, key: str, body: dict[str, Any], region: str) -> None:
    s3 = boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
    )
    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(body, default=str).encode("utf-8"),
        ContentType="application/json",
    )


def _write_sources(
    *,
    job_id: str,
    account_key: str,
    envelope: dict[str, Any],
) -> str:
    settings = load_settings()
    bucket = settings.OUTPUT_BUCKET
    if not bucket:
        raise RuntimeError("OUTPUT_BUCKET not configured")
    prefix = f"jobs/{job_id}/raw/{account_key}"
    _put_json(bucket, f"{prefix}/envelope.json", envelope, settings.AWS_REGION)
    for source, payload in envelope.get("sources", {}).items():
        _put_json(
            bucket,
            f"{prefix}/{source}.json",
            payload if isinstance(payload, dict) else {"value": payload},
            settings.AWS_REGION,
        )
    return prefix


def collect_account(
    account_id: str,
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
) -> TaskResult:
    """Per-member (Mode 2) or per-member inventory/security/TA/support (Mode 1)."""
    t0 = time.monotonic()
    settings = load_settings()
    clear_cache()
    session = get_session_for(account_id, tam_id)
    session.client("sts", region_name=settings.AWS_REGION).get_caller_identity()

    def ce():
        return make_client(session, "ce", region_name=settings.CE_REGION)

    def sp():
        return make_client(session, "savingsplans", region_name=settings.CE_REGION)

    def coh():
        return make_client(
            session, "cost-optimization-hub", region_name=settings.COH_REGION
        )

    def support(_aid: str):
        return make_client(session, "support", region_name=settings.SUPPORT_REGION)

    def ta(_aid: str):
        return make_client(
            session, "trustedadvisor", region_name=settings.TRUSTED_ADVISOR_REGION
        )

    def iam(_aid: str):
        return make_client(session, "iam", region_name=settings.AWS_REGION)

    sources = {
        "cost": _to_dict(
            collect_cost(
                client_factory=ce, account_ids=[account_id], start=start, end=end
            )
        ),
        "commitments": _to_dict(
            collect_commitments(
                ce_client_factory=ce, sp_client_factory=sp, start=start, end=end
            )
        ),
        "optimization": _to_dict(collect_optimization(client_factory=coh)),
        "trusted_advisor": _to_dict(
            collect_trusted_advisor(
                ta_client_factory=ta,
                support_client_factory=support,
                account_ids=[account_id],
            )
        ),
        "support": _to_dict(
            collect_support(
                client_factory=support,
                account_ids=[account_id],
                after=datetime(start.year, start.month, start.day, tzinfo=timezone.utc),
            )
        ),
        "inventory": _to_dict(
            collect_inventory(
                session_factory=lambda _a: session,
                account_ids=[account_id],
                home_region=settings.AWS_REGION,
            )
        ),
        "security": _to_dict(
            collect_security(client_factory=iam, account_ids=[account_id])
        ),
    }
    envelope = {
        "kind": "collect_account",
        "account_id": account_id,
        "sources": sources,
    }
    prefix = _write_sources(job_id=job_id, account_key=account_id, envelope=envelope)
    summary = {k: {"status": v.get("status"), "reason": v.get("reason", "")} for k, v in sources.items()}
    return TaskResult(
        task_id=f"account:{account_id}",
        kind="collect_account",
        account_id=account_id,
        status="ok",
        summary=summary,
        duration_ms=int((time.monotonic() - t0) * 1000),
        s3_prefix=prefix,
    )


def collect_payer(
    management_id: str,
    member_ids: list[str],
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
) -> TaskResult:
    """Mode 1 payer-scoped CE / commitments / COH filtered to members."""
    t0 = time.monotonic()
    settings = load_settings()
    clear_cache()
    session = get_session_for(management_id, tam_id)
    session.client("sts", region_name=settings.AWS_REGION).get_caller_identity()

    def ce():
        return make_client(session, "ce", region_name=settings.CE_REGION)

    def sp():
        return make_client(session, "savingsplans", region_name=settings.CE_REGION)

    def coh():
        return make_client(
            session, "cost-optimization-hub", region_name=settings.COH_REGION
        )

    accounts = list(member_ids) or [management_id]
    sources = {
        "cost": _to_dict(
            collect_cost(client_factory=ce, account_ids=accounts, start=start, end=end)
        ),
        "commitments": _to_dict(
            collect_commitments(
                ce_client_factory=ce, sp_client_factory=sp, start=start, end=end
            )
        ),
        "optimization": _to_dict(collect_optimization(client_factory=coh)),
    }
    envelope = {
        "kind": "collect_payer",
        "account_id": management_id,
        "member_ids": accounts,
        "sources": sources,
    }
    prefix = _write_sources(job_id=job_id, account_key="payer", envelope=envelope)
    summary = {k: {"status": v.get("status"), "reason": v.get("reason", "")} for k, v in sources.items()}
    return TaskResult(
        task_id=f"payer:{management_id}",
        kind="collect_payer",
        account_id=management_id,
        status="ok",
        summary=summary,
        duration_ms=int((time.monotonic() - t0) * 1000),
        s3_prefix=prefix,
    )


def run_task_unit(
    task: Task,
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
) -> TaskResult:
    try:
        if task.kind == "collect_payer":
            return collect_payer(
                task.account_id,
                list(task.member_ids),
                job_id=job_id,
                tam_id=tam_id,
                start=start,
                end=end,
            )
        return collect_account(
            task.account_id,
            job_id=job_id,
            tam_id=tam_id,
            start=start,
            end=end,
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("collect unit failed kind=%s account=%s", task.kind, task.account_id)
        return TaskResult(
            task_id=f"{task.kind}:{task.account_id}",
            kind=task.kind,
            account_id=task.account_id,
            status="error",
            error=str(exc)[:200],
        )
