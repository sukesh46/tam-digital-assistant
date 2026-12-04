"""Pure collect units: one account or one payer → S3 raw + status summary."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timezone
from typing import Any, Callable

import boto3

from agent.pipeline.collectors.aws_calls import current_throttles, make_client
from agent.pipeline.collectors.commitments import collect_commitments
from agent.pipeline.collectors.cost_explorer import collect_cost
from agent.pipeline.collectors.cost_opt_hub import collect_optimization
from agent.pipeline.collectors.cross_account import (
    classify_arn_refs,
    collect_cross_account,
)
from agent.pipeline.collectors.iam_security import collect_security
from agent.pipeline.collectors.registry import PAYER_KEYS, SOURCE_KEYS
from agent.pipeline.collectors.inventory import collect_inventory
from agent.pipeline.collectors.support_cases import collect_support
from agent.pipeline.collectors.trusted_advisor import collect_trusted_advisor
from agent.pipeline.execution.scheduler import (
    WorkItem,
    WorkResult,
    derive_unit_status,
    run_scheduler,
    shared_global_semaphore,
)
from agent.pipeline.execution.types import Task, TaskResult
from agent.pipeline.progress import Progress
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


def _service_limits(settings) -> dict[str, int]:
    return {
        "cost": settings.COLLECT_SERVICE_CE_CONCURRENCY,
        "commitments": settings.COLLECT_SERVICE_CE_CONCURRENCY,
        "support": settings.COLLECT_SERVICE_SUPPORT_CONCURRENCY,
    }


SourceReporter = Callable[[str, str], None]


def _source_reporter(job_id: str, unit_key: str) -> SourceReporter | None:
    """Best-effort live per-source progress for one unit (an account, or "payer").

    Writes are idempotent (one nested key per source and unit), so a retried source
    or a second report from the orchestrator never double-counts."""
    if not job_id:
        return None
    try:
        if not load_settings().JOBS_TABLE:
            return None
        progress = Progress(job_id)
    except Exception:  # noqa: BLE001 — progress must never fail a collect unit
        return None
    lock = threading.Lock()

    def report(source: str, status: str) -> None:
        try:
            with lock:
                progress.source_done(source, unit_key, status)
        except Exception:  # noqa: BLE001
            log.warning("source progress not recorded source=%s unit=%s", source, unit_key)

    return report


def _unit_sources(task: Task) -> tuple[str, ...]:
    if task.kind == "collect_payer":
        return tuple(PAYER_KEYS)
    return tuple(k for k in SOURCE_KEYS if k not in set(task.skip_sources))


def _run_sources_concurrent(
    *,
    account_id: str,
    source_fns: dict[str, Callable[[], dict[str, Any]]],
    on_source: SourceReporter | None = None,
) -> dict[str, dict[str, Any]]:
    """Run per-source callables under the scheduler (D13: wall time ≈ max)."""
    settings = load_settings()
    items = [
        WorkItem(task_id=f"{account_id}:{name}", source=name, account_id=account_id)
        for name in source_fns
    ]

    def _run(item: WorkItem) -> WorkResult:
        t0 = time.monotonic()
        try:
            payload = source_fns[item.source]()
            status = str(payload.get("status") or "error")
            # A failed source that hit exhausted-retry throttling gets one more try
            # from the scheduler's final pass (the call stats record the throttle).
            if status == "ok":
                wr_status = "ok"
            elif current_throttles() > 0:
                wr_status = "throttled"
            else:
                wr_status = "error"
            if on_source is not None and wr_status != "throttled":
                on_source(item.source, status)
            return WorkResult(
                task_id=item.task_id,
                source=item.source,
                account_id=item.account_id,
                status=wr_status,  # type: ignore[arg-type]
                duration_ms=int((time.monotonic() - t0) * 1000),
                payload=payload,
            )
        except Exception as exc:  # noqa: BLE001
            return WorkResult(
                task_id=item.task_id,
                source=item.source,
                account_id=item.account_id,
                status="error",
                duration_ms=int((time.monotonic() - t0) * 1000),
                error=str(exc)[:200],
                payload={
                    "status": "error",
                    "reason": str(exc)[:200],
                    "how_to_enable": "",
                    "data": {},
                    "per_account": {},
                },
            )

    results = run_scheduler(
        items,
        _run,
        global_workers=settings.COLLECT_GLOBAL_WORKERS,
        per_account=settings.COLLECT_PER_ACCOUNT_CONCURRENCY,
        service_limits=_service_limits(settings),
        deadline_seconds=float(settings.COLLECT_DEADLINE_SECONDS),
        retry_throttled=True,
        global_semaphore=shared_global_semaphore(settings.COLLECT_GLOBAL_WORKERS),
    )
    out: dict[str, dict[str, Any]] = {}
    for wr in results:
        payload = wr.payload if isinstance(wr.payload, dict) else {
            "status": "error",
            "reason": wr.error or "scheduler failure",
            "how_to_enable": "",
            "data": {},
            "per_account": {},
        }
        if wr.status == "timed_out":
            # Section statuses stay within the schema (ok/insufficient/denied/error);
            # the flag keeps the distinction for diagnostics and the unit summary.
            payload = {
                "status": "error",
                "timed_out": True,
                "reason": "This source timed out during collection.",
                "how_to_enable": "",
                "data": {},
                "per_account": {},
            }
        out[wr.source] = payload
        if on_source is not None:
            # Final word for every source (covers throttled retries and timeouts).
            on_source(wr.source, str(payload.get("status") or "error"))
    return out


def collect_account(
    account_id: str,
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
    selected_ids: tuple[str, ...] = (),
    org_account_ids: tuple[str, ...] | None = None,
    external_id_param: str | None = None,
    requested_by: str | None = None,
    skip_sources: tuple[str, ...] = (),
) -> TaskResult:
    """Per-member (Mode 2) or per-member inventory/security/TA/support (Mode 1)."""
    t0 = time.monotonic()
    settings = load_settings()
    clear_cache(account_id)
    session = get_session_for(
        account_id,
        tam_id,
        external_id_param=external_id_param,
        requested_by=requested_by,
    )
    in_scope = list(selected_ids) or [account_id]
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

    source_fns: dict[str, Callable[[], dict[str, Any]]] = {
        "cost": lambda: _to_dict(
            collect_cost(
                client_factory=ce, account_ids=[account_id], start=start, end=end
            )
        ),
        "commitments": lambda: _to_dict(
            collect_commitments(
                ce_client_factory=ce, sp_client_factory=sp, start=start, end=end
            )
        ),
        "optimization": lambda: _to_dict(collect_optimization(client_factory=coh)),
        "trusted_advisor": lambda: _to_dict(
            collect_trusted_advisor(
                ta_client_factory=ta,
                support_client_factory=support,
                account_ids=[account_id],
            )
        ),
        "support": lambda: _to_dict(
            collect_support(
                client_factory=support,
                account_ids=[account_id],
                after=datetime(start.year, start.month, start.day, tzinfo=timezone.utc),
            )
        ),
        "inventory": lambda: _to_dict(
            collect_inventory(
                session_factory=lambda _a: session,
                account_ids=[account_id],
                home_region=settings.AWS_REGION,
            )
        ),
        "security": lambda: _to_dict(
            collect_security(client_factory=iam, account_ids=[account_id])
        ),
        "cross_account": lambda: _to_dict(
            collect_cross_account(
                session_factory=lambda _a: session,
                account_ids=[account_id],
                home_region=settings.AWS_REGION,
                selected_accounts=in_scope,
                org_account_ids=None if org_account_ids is None else list(org_account_ids),
                try_list_org_accounts=False,  # ListAccounts runs once per job, not per account
                job_id=job_id,
            )
        ),
    }
    for name in skip_sources:
        source_fns.pop(name, None)
    sources = _run_sources_concurrent(
        account_id=account_id,
        source_fns=source_fns,
        on_source=_source_reporter(job_id, account_id),
    )
    # Zero-extra-call ARN harvest from inventory → fold into cross_account.
    inv = sources.get("inventory") or {}
    xa = sources.get("cross_account") or {}
    if inv.get("status") == "ok" and xa.get("status") == "ok":
        arn_refs = list((inv.get("data") or {}).get("arn_refs") or [])
        if arn_refs:
            classified = classify_arn_refs(
                arn_refs,
                scanned_account=account_id,
                selected_accounts=in_scope,
                org_account_ids=None if org_account_ids is None else list(org_account_ids),
            )
            xa_data = dict(xa.get("data") or {})
            xa_data["refs"] = list(xa_data.get("refs") or []) + classified
            xa = {**xa, "data": xa_data}
            sources["cross_account"] = xa
    unit_status = derive_unit_status(sources)
    envelope = {
        "kind": "collect_account",
        "account_id": account_id,
        "sources": sources,
        "unit_status": unit_status,
    }
    prefix = _write_sources(job_id=job_id, account_key=account_id, envelope=envelope)
    summary = {
        k: {"status": v.get("status"), "reason": v.get("reason", "")}
        for k, v in sources.items()
    }
    return TaskResult(
        task_id=f"account:{account_id}",
        kind="collect_account",
        account_id=account_id,
        status=unit_status if unit_status != "failed" else "failed",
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
    external_id_param: str | None = None,
    requested_by: str | None = None,
) -> TaskResult:
    """Mode 1 payer-scoped CE / commitments / COH filtered to members."""
    t0 = time.monotonic()
    settings = load_settings()
    clear_cache(management_id)
    session = get_session_for(
        management_id,
        tam_id,
        external_id_param=external_id_param,
        requested_by=requested_by,
    )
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
    source_fns: dict[str, Callable[[], dict[str, Any]]] = {
        "cost": lambda: _to_dict(
            collect_cost(client_factory=ce, account_ids=accounts, start=start, end=end)
        ),
        "commitments": lambda: _to_dict(
            collect_commitments(
                ce_client_factory=ce, sp_client_factory=sp, start=start, end=end
            )
        ),
        "optimization": lambda: _to_dict(collect_optimization(client_factory=coh)),
    }
    sources = _run_sources_concurrent(
        account_id=management_id,
        source_fns=source_fns,
        on_source=_source_reporter(job_id, "payer"),
    )
    unit_status = derive_unit_status(sources)
    envelope = {
        "kind": "collect_payer",
        "account_id": management_id,
        "member_ids": accounts,
        "sources": sources,
        "unit_status": unit_status,
    }
    prefix = _write_sources(job_id=job_id, account_key="payer", envelope=envelope)
    summary = {
        k: {"status": v.get("status"), "reason": v.get("reason", "")}
        for k, v in sources.items()
    }
    return TaskResult(
        task_id=f"payer:{management_id}",
        kind="collect_payer",
        account_id=management_id,
        status=unit_status if unit_status != "failed" else "failed",
        summary=summary,
        duration_ms=int((time.monotonic() - t0) * 1000),
        s3_prefix=prefix,
    )


def _report_account_progress(task: Task, job_id: str, result: TaskResult) -> None:
    """Worker-side live progress: each finished member account is counted as it
    completes (not in one batch after the whole collect). Payer tasks are not
    members, so they are reflected in the sources instead."""
    if task.kind != "collect_account" or not job_id:
        return
    try:
        if not load_settings().JOBS_TABLE:
            return
        status = "failed" if result.status in {"error", "failed"} else result.status
        Progress(job_id).account_done(task.account_id, status)
    except Exception:  # noqa: BLE001 — progress must never fail a collect unit
        log.warning("account progress not recorded account=%s", task.account_id)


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
            result = collect_payer(
                task.account_id,
                list(task.member_ids),
                job_id=job_id,
                tam_id=tam_id,
                start=start,
                end=end,
                external_id_param=task.external_id_param,
                requested_by=task.requested_by,
            )
        else:
            result = collect_account(
                task.account_id,
                job_id=job_id,
                tam_id=tam_id,
                start=start,
                end=end,
                selected_ids=task.selected_ids,
                org_account_ids=task.org_account_ids,
                external_id_param=task.external_id_param,
                requested_by=task.requested_by,
                skip_sources=task.skip_sources,
            )
    except Exception as exc:  # noqa: BLE001
        log.exception("collect unit failed kind=%s account=%s", task.kind, task.account_id)
        # The unit died before its sources ran (e.g. role could not be assumed):
        # mark each of its sources errored so no progress bar waits forever.
        report = _source_reporter(
            job_id, "payer" if task.kind == "collect_payer" else task.account_id
        )
        if report is not None:
            for source in _unit_sources(task):
                report(source, "error")
        result = TaskResult(
            task_id=f"{task.kind}:{task.account_id}",
            kind=task.kind,
            account_id=task.account_id,
            status="error",
            error=str(exc)[:200],
        )
    _report_account_progress(task, job_id, result)
    return result
