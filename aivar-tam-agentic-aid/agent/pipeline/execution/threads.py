"""EXECUTION_MODE=threads — bounded pool inside the Runtime container."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date
from typing import Any

from agent.pipeline.execution.collect_units import run_task_unit
from agent.pipeline.execution.types import Task, TaskResult
from config.settings import load_settings

log = logging.getLogger(__name__)


def run_tasks(
    tasks: list[Task],
    *,
    job_id: str,
    tam_id: str,
    start: date,
    end: date,
) -> dict[str, TaskResult]:
    settings = load_settings()
    workers = min(
        settings.COLLECT_GLOBAL_WORKERS or settings.THREAD_POOL_WORKERS,
        max(1, len(tasks)),
    )
    out: dict[str, TaskResult] = {}
    if not tasks:
        return out

    def _one(task: Task) -> TaskResult:
        return run_task_unit(task, job_id=job_id, tam_id=tam_id, start=start, end=end)

    # Not a ``with`` block and not as_completed(): both would wait on hung units
    # and the deadline would never apply. Wait up to the deadline, then report the
    # rest as timed_out and stop waiting (threads cannot be killed).
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = {pool.submit(_one, t): t for t in tasks}
        done, not_done = wait(futures, timeout=settings.COLLECT_DEADLINE_SECONDS)
        for fut in done:
            task = futures[fut]
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                log.exception("thread task failed %s", task)
                result = TaskResult(
                    task_id=f"{task.kind}:{task.account_id}",
                    kind=task.kind,
                    account_id=task.account_id,
                    status="error",
                    error=str(exc)[:200],
                )
            out[result.task_id] = result
        for fut in not_done:
            task = futures[fut]
            log.error("thread task timed out %s", task)
            out[f"{task.kind}:{task.account_id}"] = TaskResult(
                task_id=f"{task.kind}:{task.account_id}",
                kind=task.kind,
                account_id=task.account_id,
                status="timed_out",
                error="collect deadline exceeded",
            )
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return out
