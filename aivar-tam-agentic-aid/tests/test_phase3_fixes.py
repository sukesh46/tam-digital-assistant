"""Post-phase-9 audit fixes for Phase 3 (scheduler, progress, worker wiring)."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import pytest
from botocore.exceptions import ClientError

from agent.pipeline.collectors import aws_calls
from agent.pipeline.execution import collect_units
from agent.pipeline.execution.scheduler import (
    WorkItem,
    WorkResult,
    run_scheduler,
    shared_global_semaphore,
)
from agent.pipeline.execution.types import Task, TaskResult


def _items(n: int, account: str = "111111111111") -> list[WorkItem]:
    return [WorkItem(task_id=f"{account}:{i}", source=f"s{i}", account_id=account) for i in range(n)]


def test_deadline_returns_promptly_even_if_tasks_keep_running() -> None:
    release = threading.Event()

    def run_fn(item: WorkItem) -> WorkResult:
        release.wait(5)  # simulates a hung AWS call
        return WorkResult(item.task_id, item.source, item.account_id, "ok", 1)

    t0 = time.monotonic()
    try:
        results = run_scheduler(
            _items(3), run_fn, global_workers=3, per_account=3, deadline_seconds=0.3,
            retry_throttled=False,
        )
        elapsed = time.monotonic() - t0
    finally:
        release.set()
    assert elapsed < 2.0, f"scheduler blocked for {elapsed:.1f}s past its deadline"
    assert {r.status for r in results} == {"timed_out"}


def test_shared_global_semaphore_bounds_concurrent_runs() -> None:
    sem = shared_global_semaphore(3)
    lock = threading.Lock()
    active = peak = 0

    def run_fn(item: WorkItem) -> WorkResult:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.03)
        with lock:
            active -= 1
        return WorkResult(item.task_id, item.source, item.account_id, "ok", 1)

    def one_account(acct: str) -> None:
        run_scheduler(
            _items(6, acct), run_fn, global_workers=3, per_account=4,
            global_semaphore=sem, deadline_seconds=10,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one_account, ["111111111111", "222222222222", "333333333333", "444444444444"]))
    assert peak <= 3


def test_shared_global_semaphore_is_reused_for_same_size() -> None:
    assert shared_global_semaphore(5) is shared_global_semaphore(5)


def test_call_stats_flow_into_work_results() -> None:
    def run_fn(item: WorkItem) -> WorkResult:
        aws_calls.record_pages(pages=3)
        aws_calls.record_throttle()
        return WorkResult(item.task_id, item.source, item.account_id, "ok", 0)

    (res,) = run_scheduler(_items(1), run_fn, global_workers=1, per_account=1, deadline_seconds=5)
    assert (res.calls, res.pages, res.throttles) == (3, 3, 1)


def test_call_stats_propagate_into_helper_threads() -> None:
    def run_fn(item: WorkItem) -> WorkResult:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [aws_calls.submit_with_context(pool, aws_calls.record_pages, pages=2) for _ in range(3)]
            [f.result() for f in futs]
        return WorkResult(item.task_id, item.source, item.account_id, "ok", 0)

    (res,) = run_scheduler(_items(1), run_fn, global_workers=1, per_account=1, deadline_seconds=5)
    assert res.pages == 6


def test_guarded_records_throttle_and_collect_units_retries_once(monkeypatch) -> None:
    from agent.pipeline.collectors.base import guarded

    calls = {"n": 0}

    def flaky() -> dict[str, Any]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ClientError({"Error": {"Code": "LimitExceededException", "Message": "x"}}, "GetCostAndUsage")
        return {"ok": True}

    def source() -> dict[str, Any]:
        r = guarded("cost", "how", flaky)
        return {"status": r.status, "reason": r.reason, "how_to_enable": "", "data": r.data, "per_account": {}}

    out = collect_units._run_sources_concurrent(account_id="111111111111", source_fns={"cost": source})
    assert calls["n"] == 2, "throttled source must be retried once"
    assert out["cost"]["status"] == "ok"


def test_timed_out_status_is_preserved(monkeypatch) -> None:
    release = threading.Event()
    monkeypatch.setattr(
        collect_units, "load_settings",
        lambda: type("S", (), {
            "COLLECT_GLOBAL_WORKERS": 2, "COLLECT_PER_ACCOUNT_CONCURRENCY": 2,
            "COLLECT_SERVICE_CE_CONCURRENCY": 2, "COLLECT_SERVICE_SUPPORT_CONCURRENCY": 2,
            "COLLECT_DEADLINE_SECONDS": 0.2,
        })(),
    )

    def hung() -> dict[str, Any]:
        release.wait(5)
        return {"status": "ok", "data": {}}

    try:
        out = collect_units._run_sources_concurrent(account_id="111111111111", source_fns={"cost": hung})
    finally:
        release.set()
    assert out["cost"]["status"] == "error"  # sections stay within the schema statuses
    assert out["cost"]["timed_out"] is True


class _FakeTable:
    def __init__(self, fail_with: str | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_with = fail_with

    def update_item(self, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw)
        if self.fail_with and len(self.calls) == 1:
            raise ClientError({"Error": {"Code": self.fail_with, "Message": "m"}}, "UpdateItem")
        return {}


def _progress(table: _FakeTable):
    from agent.pipeline.progress import Progress

    p = Progress.__new__(Progress)
    p.job_id = "j1"
    p._table = table
    p._steps, p._events, p._account_status = [], [], {}
    return p


def test_account_done_is_atomic_idempotent_and_does_not_clobber_the_map() -> None:
    table = _FakeTable()
    _progress(table).account_done("111111111111", "ok")
    (call,) = table.calls
    assert "account_status.#a" in call["UpdateExpression"]
    assert "ADD accounts_done" in call["UpdateExpression"]
    assert "attribute_not_exists(account_status.#a)" in call["ConditionExpression"]
    assert call["ExpressionAttributeNames"]["#a"] == "111111111111"


def test_account_done_ignores_duplicate_report() -> None:
    table = _FakeTable(fail_with="ConditionalCheckFailedException")
    _progress(table).account_done("111111111111", "ok")  # must not raise
    assert len(table.calls) == 1


def test_account_done_initialises_missing_map_on_legacy_rows() -> None:
    table = _FakeTable(fail_with="ValidationException")
    _progress(table).account_done("111111111111", "ok")
    assert len(table.calls) == 3  # failed attempt, init, retry
    assert "if_not_exists(account_status" in table.calls[1]["UpdateExpression"]


def test_run_task_unit_reports_member_progress_but_not_payer(monkeypatch) -> None:
    reported: list[tuple[str, str]] = []

    class FakeProgress:
        def __init__(self, job_id: str) -> None:
            assert job_id == "job-1"

        def account_done(self, account_id: str, status: str) -> None:
            reported.append((account_id, status))

    monkeypatch.setattr(collect_units, "Progress", FakeProgress)
    monkeypatch.setattr(
        collect_units, "load_settings", lambda: type("S", (), {"JOBS_TABLE": "jobs"})()
    )
    monkeypatch.setattr(
        collect_units, "collect_account",
        lambda account_id, **kw: TaskResult(f"account:{account_id}", "collect_account", account_id, "partial"),
    )
    monkeypatch.setattr(
        collect_units, "collect_payer",
        lambda management_id, member_ids, **kw: TaskResult("payer:m", "collect_payer", management_id, "ok"),
    )
    from datetime import date

    common = dict(job_id="job-1", tam_id="t", start=date(2026, 1, 1), end=date(2026, 2, 1))
    collect_units.run_task_unit(Task("collect_account", "111111111111"), **common)
    collect_units.run_task_unit(Task("collect_payer", "999999999999", ("111111111111",)), **common)
    assert reported == [("111111111111", "partial")]


def test_task_payload_roundtrip() -> None:
    t = Task(
        "collect_account", "111111111111", selected_ids=("111111111111", "222222222222"),
        org_account_ids=("111111111111", "222222222222", "333333333333"),
        external_id_param="/p/x", requested_by="Sam",
    )
    assert Task.from_payload(t.to_payload()) == t
    none_org = Task("collect_account", "111111111111")
    assert Task.from_payload(none_org.to_payload()).org_account_ids is None


def test_handler_serialises_dynamo_decimals_as_numbers() -> None:
    import json

    from backend.api.handler import _resp

    body = json.loads(_resp(200, {"accounts_done": Decimal("3"), "x": Decimal("1.5")})["body"])
    assert body["accounts_done"] == 3 and isinstance(body["accounts_done"], int)
    assert body["x"] == 1.5
