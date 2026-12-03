"""Phase 3 — scheduler concurrency, fairness, timeout, retry (TDD; offline)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from agent.pipeline.execution.scheduler import (
    WorkItem,
    WorkResult,
    derive_unit_status,
    poll_deadline_seconds,
    run_scheduler,
    shard_tasks,
)


@dataclass
class FakeClock:
    now: float = 0.0
    sleeps: list[float] = field(default_factory=list)

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_global_concurrency_cap() -> None:
    clock = FakeClock()
    in_flight = 0
    max_seen = 0
    lock = threading.Lock()

    def run(item: WorkItem) -> WorkResult:
        nonlocal in_flight, max_seen
        with lock:
            in_flight += 1
            max_seen = max(max_seen, in_flight)
        clock.sleep(0.01)
        with lock:
            in_flight -= 1
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=10,
        )

    items = [
        WorkItem(task_id=f"t{i}", source="cost", account_id=f"a{i % 3}")
        for i in range(12)
    ]
    results = run_scheduler(
        items,
        run,
        global_workers=3,
        per_account=2,
        service_limits={},
        deadline_seconds=30,
        clock=clock.monotonic,
        sleep=clock.sleep,
    )
    assert len(results) == 12
    assert max_seen <= 3


def test_per_account_concurrency_cap() -> None:
    clock = FakeClock()
    per_acct: dict[str, int] = {}
    max_per: dict[str, int] = {}
    lock = threading.Lock()

    def run(item: WorkItem) -> WorkResult:
        with lock:
            per_acct[item.account_id] = per_acct.get(item.account_id, 0) + 1
            max_per[item.account_id] = max(
                max_per.get(item.account_id, 0), per_acct[item.account_id]
            )
        clock.sleep(0.01)
        with lock:
            per_acct[item.account_id] -= 1
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=10,
        )

    items = [
        WorkItem(task_id=f"a-{s}", source=s, account_id="111122223333")
        for s in ("cost", "commitments", "optimization", "support", "inventory", "security", "trusted_advisor")
    ]
    run_scheduler(
        items,
        run,
        global_workers=10,
        per_account=2,
        service_limits={},
        deadline_seconds=30,
        clock=clock.monotonic,
        sleep=clock.sleep,
    )
    assert max_per["111122223333"] <= 2


def test_round_robin_fairness_slow_account_does_not_starve_others() -> None:
    """With one slow account, others still complete before the slow one finishes all work."""
    finished_order: list[str] = []
    lock = threading.Lock()

    def run(item: WorkItem) -> WorkResult:
        if item.account_id == "slow":
            import time

            time.sleep(0.05)
        with lock:
            finished_order.append(item.account_id)
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=1,
        )

    items: list[WorkItem] = []
    for i in range(10):
        aid = "slow" if i == 0 else f"fast{i}"
        items.append(WorkItem(task_id=f"{aid}-cost", source="cost", account_id=aid))
        items.append(
            WorkItem(task_id=f"{aid}-inv", source="inventory", account_id=aid)
        )

    results = run_scheduler(
        items,
        run,
        global_workers=4,
        per_account=1,
        service_limits={},
        deadline_seconds=30,
    )
    assert len(results) == 20
    # At least one fast account finishes a task before slow finishes both.
    first_slow_second = None
    slow_count = 0
    for aid in finished_order:
        if aid == "slow":
            slow_count += 1
            if slow_count == 2:
                first_slow_second = finished_order.index(aid)
                break
    assert first_slow_second is not None
    assert any(a.startswith("fast") for a in finished_order[:first_slow_second])


def test_deadline_marks_timed_out_without_blocking() -> None:
    def run(item: WorkItem) -> WorkResult:
        import time

        time.sleep(0.2)
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=200,
        )

    items = [
        WorkItem(task_id="a", source="cost", account_id="1"),
        WorkItem(task_id="b", source="cost", account_id="2"),
    ]
    results = run_scheduler(
        items,
        run,
        global_workers=1,
        per_account=1,
        service_limits={},
        deadline_seconds=0.05,
    )
    assert any(r.status == "timed_out" for r in results)
    assert len(results) == 2


def test_throttled_tasks_get_final_retry_pass() -> None:
    attempts: dict[str, int] = {}

    def run(item: WorkItem) -> WorkResult:
        attempts[item.task_id] = attempts.get(item.task_id, 0) + 1
        if attempts[item.task_id] == 1:
            return WorkResult(
                task_id=item.task_id,
                source=item.source,
                account_id=item.account_id,
                status="throttled",
                duration_ms=1,
                throttles=1,
            )
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=1,
        )

    items = [WorkItem(task_id="t1", source="cost", account_id="1")]
    results = run_scheduler(
        items,
        run,
        global_workers=2,
        per_account=2,
        service_limits={"cost": 1},
        deadline_seconds=30,
        retry_throttled=True,
    )
    assert attempts["t1"] == 2
    assert results[0].status == "ok"


def test_per_account_wall_time_is_max_not_sum() -> None:
    """Seven sources of 50ms each in parallel → account wall ~50ms, not 350ms."""
    import time

    def run(item: WorkItem) -> WorkResult:
        t0 = time.monotonic()
        time.sleep(0.05)
        return WorkResult(
            task_id=item.task_id,
            source=item.source,
            account_id=item.account_id,
            status="ok",
            duration_ms=int((time.monotonic() - t0) * 1000),
        )

    sources = (
        "cost",
        "commitments",
        "optimization",
        "support",
        "inventory",
        "security",
        "trusted_advisor",
    )
    items = [
        WorkItem(task_id=s, source=s, account_id="111122223333") for s in sources
    ]
    t0 = time.monotonic()
    results = run_scheduler(
        items,
        run,
        global_workers=7,
        per_account=7,
        service_limits={},
        deadline_seconds=30,
    )
    wall_ms = (time.monotonic() - t0) * 1000
    assert len(results) == 7
    assert wall_ms < 250  # well under sum(7*50)=350


def test_derive_unit_status() -> None:
    assert derive_unit_status({"a": {"status": "ok"}, "b": {"status": "ok"}}) == "ok"
    assert (
        derive_unit_status({"a": {"status": "ok"}, "b": {"status": "error"}})
        == "partial"
    )
    assert (
        derive_unit_status({"a": {"status": "error"}, "b": {"status": "denied"}})
        == "failed"
    )
    assert derive_unit_status({}) == "failed"


def test_poll_deadline_formula() -> None:
    # waves=ceil(21/20)=2; 2 * 900 * 3 + 120 = 5520
    assert poll_deadline_seconds(accounts=21, cap=20, timeout=900, attempts=3, margin=120) == 5520


def test_shard_tasks() -> None:
    tasks = [f"a{i}" for i in range(5)]
    shards = shard_tasks(tasks, per_shard=2)
    assert shards == [["a0", "a1"], ["a2", "a3"], ["a4"]]
