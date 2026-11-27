"""Phase 11 — execution backends (TDD; no live AWS)."""

from __future__ import annotations

from agent.pipeline.execution import build_tasks
from agent.pipeline.execution.merge import _merge_source
from backend.dispatcher.handler import _session_id


def test_build_tasks_mode2_members_only() -> None:
    tasks = build_tasks(member_ids=["111122223333", "444455556666"], management_id=None)
    assert len(tasks) == 2
    assert all(t.kind == "collect_account" for t in tasks)


def test_build_tasks_mode1_payer_plus_members() -> None:
    tasks = build_tasks(
        member_ids=["222233334444"],
        management_id="111122223333",
    )
    assert tasks[0].kind == "collect_payer"
    assert tasks[0].account_id == "111122223333"
    assert tasks[1].kind == "collect_account"


def test_merge_source_single() -> None:
    members = [
        {
            "sources": {
                "cost": {
                    "status": "ok",
                    "reason": "",
                    "data": {"x": 1},
                    "per_account": {},
                }
            }
        }
    ]
    out = _merge_source(members, "cost")
    assert out["status"] == "ok"
    assert out["data"]["x"] == 1


def test_dispatcher_session_id_long_enough() -> None:
    sid = _session_id("abc", "373949235677")
    assert len(sid) >= 33
