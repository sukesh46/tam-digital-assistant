"""Collector execution backends: threads | microvm."""

from __future__ import annotations

from datetime import date
from typing import Any

from agent.pipeline.collectors.registry import PAYER_KEYS
from agent.pipeline.execution.types import Task, TaskResult
from config.settings import load_settings


def build_tasks(
    *,
    member_ids: list[str],
    management_id: str | None,
    org_account_ids: list[str] | None = None,
    external_id_param: str | None = None,
    requested_by: str | None = None,
    excluded_sources: tuple[str, ...] = (),
) -> list[Task]:
    common: dict[str, Any] = {
        "selected_ids": tuple(member_ids),
        "org_account_ids": None if org_account_ids is None else tuple(org_account_ids),
        "external_id_param": external_id_param,
        "requested_by": requested_by,
    }
    tasks: list[Task] = []
    if management_id:
        tasks.append(
            Task(
                kind="collect_payer",
                account_id=management_id,
                member_ids=tuple(member_ids),
                label="payer",
                **common,
            )
        )
    for aid in member_ids:
        tasks.append(
            Task(
                kind="collect_account",
                account_id=aid,
                label=aid,
                # The payer task already covers cost/commitments/optimization for the
                # selected members, so members never repeat those billed calls.
                skip_sources=tuple(
                    dict.fromkeys(
                        (*(PAYER_KEYS if management_id else ()), *excluded_sources)
                    )
                ),
                **common,
            )
        )
    return tasks


def run_collect(
    tasks: list[Task],
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
    period: dict[str, str],
) -> dict[str, TaskResult]:
    settings = load_settings()
    if settings.EXECUTION_MODE == "microvm":
        from agent.pipeline.execution import microvm

        heartbeat = None
        try:
            from agent.pipeline.progress import Progress

            # Optional: orchestrator may pass a bound heartbeat; default writes
            # via a lightweight Progress instance when JOBS_TABLE is configured.
            if settings.JOBS_TABLE:
                progress = Progress(job_id)
                heartbeat = lambda _jid: progress.heartbeat()  # noqa: E731
        except Exception:  # noqa: BLE001
            heartbeat = None

        return microvm.run_tasks(
            tasks,
            job_id=job_id,
            tam_id=tam_id,
            start=start,
            end=end,
            period=period,
            heartbeat=heartbeat,
        )
    from agent.pipeline.execution import threads

    return threads.run_tasks(
        tasks, job_id=job_id, tam_id=tam_id, start=start, end=end
    )


__all__ = ["Task", "TaskResult", "build_tasks", "run_collect"]
