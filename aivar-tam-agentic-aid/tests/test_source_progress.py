"""Live per-source progress and payer-source de-duplication (offline)."""

from __future__ import annotations

from botocore.exceptions import ClientError

from agent.pipeline.collectors.registry import PAYER_KEYS, SOURCE_KEYS
from agent.pipeline.execution import build_tasks
from agent.pipeline.execution.collect_units import _unit_sources
from agent.pipeline.execution.types import Task
from agent.pipeline.progress import Progress


class _Table:
    def __init__(self, fail_condition: bool = False) -> None:
        self.updates: list[dict] = []
        self.fail_condition = fail_condition

    def update_item(self, **kwargs):  # noqa: ANN003
        if self.fail_condition and "ConditionExpression" in kwargs:
            raise ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem"
            )
        self.updates.append(kwargs)


def _progress(table: _Table) -> Progress:
    p = Progress.__new__(Progress)
    p.job_id = "job-1"
    p._table = table  # noqa: SLF001
    return p


def test_begin_sources_sets_totals_and_empty_maps() -> None:
    t = _Table()
    _progress(t).begin_sources({"cost": 1, "support": 3})
    vals = t.updates[0]["ExpressionAttributeValues"]
    assert vals[":t"] == {"cost": 1, "support": 3}
    assert vals[":p"] == {"cost": {}, "support": {}}


def test_source_done_writes_nested_key_and_requires_initialised_source() -> None:
    t = _Table()
    _progress(t).source_done("cost", "111122223333", "ok")
    u = t.updates[0]
    assert u["UpdateExpression"].startswith("SET source_progress.#s.#u = :v")
    assert u["ConditionExpression"] == "attribute_exists(source_progress.#s)"


def test_safety_net_does_not_overwrite_a_worker_report() -> None:
    t = _Table()
    _progress(t).source_done("cost", "x", "error", overwrite=False)
    assert "attribute_not_exists(source_progress.#s.#u)" in t.updates[0]["ConditionExpression"]


def test_source_done_swallows_already_reported() -> None:
    _progress(_Table(fail_condition=True)).source_done("cost", "x", "error", overwrite=False)


def test_members_skip_payer_sources_only_when_a_payer_task_exists() -> None:
    mode1 = build_tasks(member_ids=["111122223333"], management_id="999900001111")
    member = next(t for t in mode1 if t.kind == "collect_account")
    assert set(member.skip_sources) == set(PAYER_KEYS)
    assert set(_unit_sources(member)) == set(SOURCE_KEYS) - set(PAYER_KEYS)
    mode2 = build_tasks(member_ids=["111122223333"], management_id=None)
    assert mode2[0].skip_sources == ()
    assert set(_unit_sources(mode2[0])) == set(SOURCE_KEYS)


def test_skip_sources_survive_the_step_functions_payload() -> None:
    task = Task(kind="collect_account", account_id="111122223333", skip_sources=("cost",))
    assert Task.from_payload(task.to_payload()).skip_sources == ("cost",)
    assert Task.from_payload({"kind": "collect_account", "account_id": "1"}).skip_sources == ()
