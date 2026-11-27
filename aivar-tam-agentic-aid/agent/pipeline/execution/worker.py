"""Worker entry for a single collect_* microVM (called with a Step Functions task token)."""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any

import boto3

from agent.pipeline.execution.collect_units import run_task_unit
from agent.pipeline.execution.types import Task
from config.settings import load_settings

log = logging.getLogger(__name__)


def run_collect_worker(payload: dict[str, Any]) -> dict[str, Any]:
    settings = load_settings()
    token = str(payload.get("task_token") or "")
    kind = str(payload.get("kind") or "collect_account")
    account_id = str(payload.get("account_id") or "")
    job_id = str(payload.get("job_id") or "")
    tam_id = str(payload.get("tam_id") or settings.DEFAULT_TAM_ID)
    member_ids = [str(a) for a in (payload.get("member_ids") or [])]
    start = date.fromisoformat(str(payload.get("period_start") or payload["period"]["start"])[:10])
    end = date.fromisoformat(str(payload.get("period_end") or payload["period"]["end"])[:10])

    task = Task(
        kind=kind if kind in {"collect_account", "collect_payer"} else "collect_account",  # type: ignore[arg-type]
        account_id=account_id,
        member_ids=tuple(member_ids),
    )
    sfn = boto3.client("stepfunctions", region_name=settings.AWS_REGION)
    try:
        result = run_task_unit(task, job_id=job_id, tam_id=tam_id, start=start, end=end)
        body = {
            "kind": result.kind,
            "account_id": result.account_id,
            "status": result.status,
            "summary": result.summary,
            "s3_prefix": result.s3_prefix,
            "duration_ms": result.duration_ms,
            "error": result.error,
        }
        if token:
            sfn.send_task_success(taskToken=token, output=json.dumps(body))
        return body
    except Exception as exc:  # noqa: BLE001
        log.exception("collect worker failed")
        err = {"kind": kind, "account_id": account_id, "status": "error", "error": str(exc)[:200]}
        if token:
            try:
                sfn.send_task_failure(
                    taskToken=token,
                    error="CollectWorkerError",
                    cause=str(exc)[:200],
                )
            except Exception:  # noqa: BLE001
                log.exception("send_task_failure failed")
        return err
