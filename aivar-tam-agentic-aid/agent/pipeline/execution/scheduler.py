"""Bounded collector scheduler: global, per-account, and per-service limits."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from agent.pipeline.collectors import aws_calls

log = logging.getLogger(__name__)

WorkStatus = Literal["ok", "error", "timed_out", "throttled"]


@dataclass(frozen=True)
class WorkItem:
    task_id: str
    source: str
    account_id: str
    region: str | None = None


@dataclass
class WorkResult:
    task_id: str
    source: str
    account_id: str
    status: WorkStatus
    duration_ms: int
    region: str | None = None
    calls: int = 0
    pages: int = 0
    throttles: int = 0
    error: str = ""
    payload: Any = None


RunFn = Callable[[WorkItem], WorkResult]
ClockFn = Callable[[], float]
SleepFn = Callable[[float], None]


_SHARED_LOCK = threading.Lock()
_SHARED_GLOBAL: dict[int, threading.Semaphore] = {}


def shared_global_semaphore(workers: int) -> threading.Semaphore:
    """Process-wide global limit, so concurrent run_scheduler calls (one per
    account in threads mode) share ONE cap instead of each getting their own."""
    size = max(1, int(workers))
    with _SHARED_LOCK:
        if size not in _SHARED_GLOBAL:
            _SHARED_GLOBAL[size] = threading.Semaphore(size)
        return _SHARED_GLOBAL[size]


def shard_tasks(items: list[Any], *, per_shard: int) -> list[list[Any]]:
    """Partition items into groups of ``per_shard`` (ACCOUNTS_PER_MICROVM)."""
    if per_shard < 1:
        raise ValueError("per_shard must be >= 1")
    return [items[i : i + per_shard] for i in range(0, len(items), per_shard)]


def poll_deadline_seconds(
    *,
    accounts: int,
    cap: int,
    timeout: int,
    attempts: int,
    margin: int = 120,
) -> int:
    """waves × timeout × attempts + margin; waves = ceil(accounts / cap)."""
    waves = max(1, math.ceil(max(accounts, 1) / max(cap, 1)))
    return int(waves * timeout * attempts + margin)


def derive_unit_status(sources: dict[str, Any]) -> Literal["ok", "partial", "failed"]:
    """Derive collect-unit status from per-source statuses (D12)."""
    if not sources:
        return "failed"
    statuses = [str((v or {}).get("status") or "error") for v in sources.values()]
    okish = {"ok"}
    bad = {"error", "denied", "insufficient", "timed_out", "failed"}
    if all(s in okish for s in statuses):
        return "ok"
    if any(s in okish for s in statuses):
        return "partial"
    if any(s not in bad and s != "ok" for s in statuses):
        # unknown codes: treat like partial if mixed else failed
        if any(s == "ok" for s in statuses):
            return "partial"
    return "failed"


def _round_robin(items: list[WorkItem]) -> list[WorkItem]:
    """Interleave by account_id so one slow account cannot monopolise the queue."""
    by_acct: dict[str, deque[WorkItem]] = defaultdict(deque)
    order: list[str] = []
    for item in items:
        if item.account_id not in by_acct:
            order.append(item.account_id)
        by_acct[item.account_id].append(item)
    out: list[WorkItem] = []
    while any(by_acct[a] for a in order):
        for aid in order:
            if by_acct[aid]:
                out.append(by_acct[aid].popleft())
    return out


def run_scheduler(
    items: list[WorkItem],
    run_fn: RunFn,
    *,
    global_workers: int,
    per_account: int,
    service_limits: dict[str, int] | None = None,
    deadline_seconds: float = 600,
    retry_throttled: bool = True,
    clock: ClockFn | None = None,
    sleep: SleepFn | None = None,
    global_semaphore: threading.Semaphore | None = None,
) -> list[WorkResult]:
    """Run work items under global / per-account / per-service semaphores.

    Throttled results get one final retry pass after the main pass.
    """
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    service_limits = service_limits or {}
    started = clock()
    deadline_at = started + deadline_seconds

    global_sem = global_semaphore or threading.Semaphore(max(1, global_workers))
    acct_sems: dict[str, threading.Semaphore] = {}
    svc_sems: dict[str, threading.Semaphore] = {
        k: threading.Semaphore(max(1, v)) for k, v in service_limits.items()
    }
    acct_lock = threading.Lock()

    def _acct_sem(account_id: str) -> threading.Semaphore:
        with acct_lock:
            if account_id not in acct_sems:
                acct_sems[account_id] = threading.Semaphore(max(1, per_account))
            return acct_sems[account_id]

    results: dict[str, WorkResult] = {}
    results_lock = threading.Lock()

    def _execute(item: WorkItem) -> WorkResult:
        if clock() >= deadline_at:
            return WorkResult(
                task_id=item.task_id,
                source=item.source,
                account_id=item.account_id,
                region=item.region,
                status="timed_out",
                duration_ms=0,
                error="deadline exceeded before start",
            )
        global_sem.acquire()
        acct = _acct_sem(item.account_id)
        acct.acquire()
        svc = svc_sems.get(item.source)
        if svc:
            svc.acquire()
        t0 = clock()
        try:
            remaining = deadline_at - clock()
            if remaining <= 0:
                return WorkResult(
                    task_id=item.task_id,
                    source=item.source,
                    account_id=item.account_id,
                    region=item.region,
                    status="timed_out",
                    duration_ms=0,
                    error="deadline exceeded",
                )
            stats, token = aws_calls.begin_call_stats()
            try:
                result = run_fn(item)
            finally:
                aws_calls.end_call_stats(token)
            if not (result.calls or result.pages or result.throttles):
                result.calls = stats.pages
                result.pages = stats.pages
                result.throttles = stats.throttles
            result.duration_ms = result.duration_ms or int((clock() - t0) * 1000)
            result.region = result.region if result.region is not None else item.region
            log.info(
                "task_id=%s source=%s account=%s region=%s duration_ms=%s calls=%s pages=%s throttles=%s status=%s",
                result.task_id,
                result.source,
                result.account_id,
                result.region,
                result.duration_ms,
                result.calls,
                result.pages,
                result.throttles,
                result.status,
            )
            return result
        except Exception as exc:  # noqa: BLE001
            log.exception("scheduler task failed id=%s", item.task_id)
            return WorkResult(
                task_id=item.task_id,
                source=item.source,
                account_id=item.account_id,
                region=item.region,
                status="error",
                duration_ms=int((clock() - t0) * 1000),
                error=str(exc)[:200],
            )
        finally:
            if svc:
                svc.release()
            acct.release()
            global_sem.release()

    def _run_batch(batch: list[WorkItem]) -> None:
        if not batch:
            return
        workers = min(max(1, global_workers), len(batch))
        # Not a ``with`` block: leaving it would join threads that are still inside
        # a hung AWS call and defeat the deadline. Threads cannot be killed, so we
        # stop waiting, cancel anything not yet started and report timed_out.
        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            futures: dict[Future[WorkResult], WorkItem] = {
                pool.submit(_execute, item): item for item in batch
            }
            for fut, item in futures.items():
                timeout = max(0.01, deadline_at - clock())
                try:
                    result = fut.result(timeout=timeout)
                except (Exception, CancelledError) as exc:  # noqa: BLE001 — TimeoutError etc.
                    result = WorkResult(
                        task_id=item.task_id,
                        source=item.source,
                        account_id=item.account_id,
                        region=item.region,
                        status="timed_out",
                        duration_ms=0,
                        error=(str(exc) or type(exc).__name__)[:200],
                    )
                with results_lock:
                    results[item.task_id] = result
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    ordered = _round_robin(items)
    _run_batch(ordered)

    if retry_throttled:
        retry_items = [
            item
            for item in ordered
            if results.get(item.task_id) and results[item.task_id].status == "throttled"
        ]
        if retry_items and clock() < deadline_at:
            _run_batch(retry_items)

    # Preserve input order in output
    return [results[i.task_id] for i in items if i.task_id in results]
