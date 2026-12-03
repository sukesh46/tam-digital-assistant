"""Phase 3 — truthful progress / heartbeat / unit status (offline)."""

from __future__ import annotations

from agent.pipeline.execution.microvm import run_tasks
from agent.pipeline.execution.scheduler import derive_unit_status
from agent.pipeline.execution.types import Task


class _FakeTable:
    def __init__(self) -> None:
        self.updates: list[dict] = []

    def update_item(self, **kwargs):  # noqa: ANN003
        self.updates.append(kwargs)


def test_unit_all_failed_is_not_ok() -> None:
    assert (
        derive_unit_status(
            {
                "cost": {"status": "error"},
                "support": {"status": "denied"},
            }
        )
        == "failed"
    )


def test_heartbeat_written_during_sfn_poll(monkeypatch) -> None:  # noqa: ANN001
    heartbeats: list[str] = []

    class FakeSFN:
        def __init__(self) -> None:
            self.n = 0

        def start_execution(self, **_kwargs):  # noqa: ANN003
            return {"executionArn": "arn:aws:states:us-east-1:1:execution:x:y"}

        def describe_execution(self, **_kwargs):  # noqa: ANN003
            self.n += 1
            if self.n < 3:
                return {"status": "RUNNING"}
            return {
                "status": "SUCCEEDED",
                "output": '{"results":[{"kind":"collect_account","account_id":"111122223333","status":"ok","summary":{}}]}',
            }

    monkeypatch.setenv("COLLECT_STATE_MACHINE_ARN", "arn:aws:states:us-east-1:1:stateMachine:x")
    monkeypatch.setenv("MICROVM_CAP", "20")
    monkeypatch.setenv("COLLECT_SFN_TASK_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("COLLECT_SFN_TASK_ATTEMPTS", "1")
    import importlib
    import config.settings as settings_mod
    import agent.pipeline.execution.microvm as microvm_mod

    importlib.reload(settings_mod)
    monkeypatch.setattr(microvm_mod.time, "sleep", lambda _s: None)

    tasks = [Task(kind="collect_account", account_id="111122223333")]
    results = run_tasks(
        tasks,
        job_id="job-1",
        tam_id="tam",
        start=__import__("datetime").date(2026, 1, 1),
        end=__import__("datetime").date(2026, 2, 1),
        period={"start": "2026-01-01", "end": "2026-02-01"},
        heartbeat=lambda jid: heartbeats.append(jid),
        sfn_client=FakeSFN(),
    )
    assert heartbeats  # at least one poll heartbeat
    assert results["collect_account:111122223333"].status == "ok"


def test_progress_account_done_increments(monkeypatch) -> None:  # noqa: ANN001
    from agent.pipeline import progress as progress_mod

    table = _FakeTable()

    class FakeResource:
        def Table(self, _name):  # noqa: ANN001, N802
            return table

    monkeypatch.setenv("JOBS_TABLE", "jobs")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)
    monkeypatch.setattr(progress_mod.boto3, "resource", lambda *a, **k: FakeResource())
    importlib.reload(progress_mod)

    p = progress_mod.Progress("job-xyz")
    p.account_done("111122223333", "ok")
    p.account_done("444455556666", "partial")
    assert len(table.updates) == 2
    assert "ADD accounts_done" in table.updates[0]["UpdateExpression"]
    # Each account is written at its own nested path (workers in different microVMs
    # must not overwrite each other's status map).
    last = table.updates[-1]
    assert last["ExpressionAttributeNames"]["#a"] == "444455556666"
    assert last["ExpressionAttributeValues"][":s"] == "partial"
