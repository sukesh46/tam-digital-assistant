"""EXECUTION_MODE=microvm — Step Functions Map + per-account Runtime sessions."""

from __future__ import annotations

import json
import logging
import time
from datetime import date
from typing import Any, Callable

import boto3

from agent.pipeline.execution.scheduler import poll_deadline_seconds, shard_tasks
from agent.pipeline.execution.types import Task, TaskResult
from config.settings import load_settings

log = logging.getLogger(__name__)

HeartbeatFn = Callable[[str], None]


def run_tasks(
    tasks: list[Task],
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
    period: dict[str, str],
    heartbeat: HeartbeatFn | None = None,
    sfn_client: Any | None = None,
) -> dict[str, TaskResult]:
    settings = load_settings()
    arn = settings.COLLECT_STATE_MACHINE_ARN
    if not arn:
        raise RuntimeError(
            "COLLECT_STATE_MACHINE_ARN is required when EXECUTION_MODE=microvm"
        )

    client = sfn_client or boto3.client("stepfunctions", region_name=settings.AWS_REGION)
    # Shard by ACCOUNTS_PER_MICROVM (default 1 = today's isolation).
    # ASSUMPTION: each shard still maps to one Map item / Runtime session for now;
    # multi-account-per-session is a future worker change. Sharding is recorded for
    # the deadline formula and bench harness.
    shards = shard_tasks(tasks, per_shard=settings.ACCOUNTS_PER_MICROVM)
    items = []
    for shard in shards:
        for t in shard:
            items.append(
                {
                    # Task.to_payload carries kind, account, members, the selected
                    # (in-scope) set, org accounts (or null), external-id param and
                    # requester; the Step Functions Map passes these to the dispatcher.
                    **t.to_payload(),
                    "job_id": job_id,
                    "tam_id": tam_id,
                    "period": period,
                    "period_start": start.isoformat(),
                    "period_end": end.isoformat(),
                    "shard_size": len(shard),
                }
            )
    execution_input = {
        "job_id": job_id,
        "tasks": items,
        "max_concurrency": settings.MICROVM_CAP,
        "accounts_per_microvm": settings.ACCOUNTS_PER_MICROVM,
    }
    log.info(
        "action=start_collect_sfn job_id=%s tasks=%s shards=%s arn_tail=%s",
        job_id,
        len(items),
        len(shards),
        arn[-40:],
    )
    started = client.start_execution(
        stateMachineArn=arn,
        name=f"collect-{job_id}"[:80],
        input=json.dumps(execution_input),
    )
    exec_arn = started["executionArn"]
    deadline = time.time() + poll_deadline_seconds(
        accounts=len(tasks),
        cap=settings.MICROVM_CAP,
        timeout=settings.COLLECT_SFN_TASK_TIMEOUT_SECONDS,
        attempts=settings.COLLECT_SFN_TASK_ATTEMPTS,
        margin=120,
    )
    while time.time() < deadline:
        if heartbeat:
            heartbeat(job_id)
        desc = client.describe_execution(executionArn=exec_arn)
        status = desc["status"]
        if status == "SUCCEEDED":
            output = json.loads(desc.get("output") or "{}")
            return _results_from_output(output, tasks)
        if status in {"FAILED", "TIMED_OUT", "ABORTED"}:
            raise RuntimeError(f"collect state machine {status}: {desc.get('error')}")
        time.sleep(5)
    raise RuntimeError("collect state machine timed out waiting")


def _results_from_output(output: dict[str, Any], tasks: list[Task]) -> dict[str, TaskResult]:
    """Map state returns a list of per-task outputs from SendTaskSuccess."""
    out: dict[str, TaskResult] = {}
    rows = output.get("results") or output.get("Tasks") or output
    if isinstance(rows, dict) and "results" in rows:
        rows = rows["results"]
    if not isinstance(rows, list):
        rows = []
    by_account: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if "account_id" in row:
            by_account[str(row["account_id"]) + ":" + str(row.get("kind") or "")] = row
            continue
        payload = row.get("Payload") or row.get("output") or row
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                continue
        if isinstance(payload, dict) and "account_id" in payload:
            key = f"{payload.get('kind')}:{payload['account_id']}"
            by_account[key] = payload

    for t in tasks:
        key = f"{t.kind}:{t.account_id}"
        row = by_account.get(key) or by_account.get(t.account_id + ":" + t.kind) or {}
        status = str(row.get("status") or "ok")
        if status in {"error", "failed", "timed_out"} or row.get("error"):
            out[key] = TaskResult(
                task_id=key,
                kind=t.kind,
                account_id=t.account_id,
                status="error" if status == "error" else status,  # type: ignore[arg-type]
                error=str(row.get("error") or row.get("cause") or "task failed")[:200],
                summary=row.get("summary") or {},
                s3_prefix=str(row.get("s3_prefix") or ""),
                duration_ms=int(row.get("duration_ms") or 0),
            )
        else:
            out[key] = TaskResult(
                task_id=key,
                kind=t.kind,
                account_id=t.account_id,
                status="partial" if status == "partial" else "ok",
                summary=row.get("summary") or {},
                s3_prefix=str(row.get("s3_prefix") or ""),
                duration_ms=int(row.get("duration_ms") or 0),
            )
    for t in tasks:
        key = f"{t.kind}:{t.account_id}"
        if key not in out:
            out[key] = TaskResult(
                task_id=key,
                kind=t.kind,
                account_id=t.account_id,
                status="error",
                error="missing from state machine output",
            )
    return out
