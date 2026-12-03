"""Post-phase-9 audit: cross-account wiring, dispatcher, template, threads."""

from __future__ import annotations

import threading
from datetime import date
from typing import Any

import pytest
from botocore.exceptions import ClientError

from agent.pipeline.execution import collect_units, threads
from agent.pipeline.execution.types import Task, TaskResult
from agent.pipeline.session_factory import _cache, clear_cache
from tests.test_app_stack_phase9 import TEMPLATE, _load_cfn


def test_threads_deadline_marks_hung_units_timed_out_and_returns(monkeypatch) -> None:
    release = threading.Event()
    monkeypatch.setattr(
        threads, "load_settings",
        lambda: type("S", (), {"COLLECT_GLOBAL_WORKERS": 2, "THREAD_POOL_WORKERS": 2,
                               "COLLECT_DEADLINE_SECONDS": 0.3})(),
    )

    def fake_unit(task: Task, **_kw: Any) -> TaskResult:
        if task.account_id.startswith("2"):
            release.wait(5)
        return TaskResult(f"collect_account:{task.account_id}", "collect_account", task.account_id, "ok")

    monkeypatch.setattr(threads, "run_task_unit", fake_unit)
    import time

    t0 = time.monotonic()
    try:
        out = threads.run_tasks(
            [Task("collect_account", "111111111111"), Task("collect_account", "222222222222")],
            job_id="j", tam_id="t", start=date(2026, 1, 1), end=date(2026, 2, 1),
        )
    finally:
        release.set()
    assert time.monotonic() - t0 < 2.0
    assert out["collect_account:111111111111"].status == "ok"
    assert out["collect_account:222222222222"].status == "timed_out"


def test_session_cache_clear_is_per_account() -> None:
    _cache.clear()
    _cache["111111111111"] = ("s1", 9e12)  # type: ignore[assignment]
    _cache["222222222222"] = ("s2", 9e12)  # type: ignore[assignment]
    clear_cache("111111111111")
    assert "111111111111" not in _cache and "222222222222" in _cache
    clear_cache()
    assert not _cache


def test_collect_account_uses_full_selection_and_job_context(monkeypatch) -> None:
    """In-scope labelling needs the whole selection; ListAccounts is not per account."""
    seen: dict[str, Any] = {}

    monkeypatch.setattr(collect_units, "clear_cache", lambda *_a, **_k: None)

    class Sess:
        def client(self, *_a, **_k):
            return type("C", (), {"get_caller_identity": lambda self: {}})()

    def fake_get_session_for(account_id, tam_id, **kw):
        seen["session_kw"] = kw
        return Sess()

    monkeypatch.setattr(collect_units, "get_session_for", fake_get_session_for)
    monkeypatch.setattr(collect_units, "_write_sources", lambda **kw: "prefix")

    def fake_xref(**kw):
        seen["xref"] = kw
        from agent.pipeline.collectors.base import Result
        return Result(status="ok", data={"refs": []}, per_account={})

    monkeypatch.setattr(collect_units, "collect_cross_account", fake_xref)

    def noop_result(*_a, **_k):
        from agent.pipeline.collectors.base import Result
        return Result(status="insufficient", reason="x", how_to_enable="y")

    for name in ("collect_cost", "collect_commitments", "collect_optimization",
                 "collect_trusted_advisor", "collect_support", "collect_inventory", "collect_security"):
        monkeypatch.setattr(collect_units, name, noop_result)

    collect_units.collect_account(
        "111111111111", job_id="job-9", tam_id="t", start=date(2026, 1, 1), end=date(2026, 2, 1),
        selected_ids=("111111111111", "222222222222"),
        org_account_ids=("111111111111", "222222222222", "333333333333"),
        external_id_param="/p/ext", requested_by="Sam",
    )
    assert set(seen["xref"]["selected_accounts"]) == {"111111111111", "222222222222"}
    assert seen["xref"]["org_account_ids"] == ["111111111111", "222222222222", "333333333333"]
    assert seen["xref"]["try_list_org_accounts"] is False
    assert seen["xref"]["job_id"] == "job-9"
    assert seen["session_kw"] == {"external_id_param": "/p/ext", "requested_by": "Sam"}


def test_cross_account_evidence_pointer_uses_real_job_id(monkeypatch) -> None:
    import agent.pipeline.collectors.cross_account as xa

    captured: dict[str, str] = {}

    def fake_region(**kw):
        captured["prefix"] = kw["evidence_prefix"]
        return [], False

    monkeypatch.setattr(xa, "_region_network_refs", fake_region)
    monkeypatch.setattr(xa, "_ram_refs", lambda **kw: ([], False))
    monkeypatch.setattr(xa, "enabled_regions", lambda *a, **k: ["us-east-1"])
    xa.collect_cross_account(
        session_factory=lambda _a: object(), account_ids=["111111111111"],
        home_region="us-east-1", try_list_org_accounts=False, job_id="job-7",
    )
    assert captured["prefix"] == "jobs/job-7/raw/111111111111/cross_account"


def test_identity_validation_returns_org_accounts_for_reuse() -> None:
    from agent.pipeline.identity import validate_management_account

    class Sts:
        def get_caller_identity(self):
            return {"Account": "999999999999"}

    class Orgs:
        def describe_organization(self):
            return {"Organization": {"MasterAccountId": "999999999999"}}

        def get_paginator(self, _n):
            return type("P", (), {"paginate": lambda self: [{"Accounts": [
                {"Id": "111111111111", "Status": "ACTIVE"}, {"Id": "333333333333", "Status": "SUSPENDED"},
            ]}]})()

    out = validate_management_account(
        management_id="999999999999", member_ids=["111111111111"],
        sts_client=Sts(), organizations_client=Orgs(),
    )
    assert out["org_account_ids"] == ["111111111111", "333333333333"]


def test_dispatcher_retries_throttling_with_backoff() -> None:
    from backend.dispatcher.handler import _invoke_with_backoff

    sleeps: list[float] = []
    calls = {"n": 0}

    def call() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "x"}}, "Invoke")
        return "ok"

    assert _invoke_with_backoff(call, sleep=sleeps.append) == "ok"
    assert len(sleeps) == 2 and sleeps[1] > 0


def test_dispatcher_does_not_retry_other_errors() -> None:
    from backend.dispatcher.handler import _invoke_with_backoff

    def call() -> None:
        raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "x"}}, "Invoke")

    with pytest.raises(ClientError):
        _invoke_with_backoff(call, sleep=lambda _s: None)


def test_template_passes_task_context_to_dispatcher_and_sets_idle_timeout() -> None:
    doc = _load_cfn(TEMPLATE)
    runtime = doc["Resources"]["AgentRuntime"]["Properties"]["LifecycleConfiguration"]
    assert "IdleRuntimeSessionTimeout" in runtime
    assert isinstance(runtime["IdleRuntimeSessionTimeout"], dict)  # parameterised, not 1800
    text = TEMPLATE.read_text(encoding="utf-8")
    for key in ("selected_ids", "org_account_ids", "external_id_param", "requested_by"):
        assert f'"{key}.$": "$.{key}"' in text
