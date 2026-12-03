"""Phase 7 — orchestrator calls validate_management_account in Mode 1 (D16)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from agent.pipeline.identity import IdentityValidationError


def test_mode1_runs_identity_validation_before_collect() -> None:
    from agent.pipeline import orchestrator as orch

    payload = {
        "job_id": "j1",
        "tam_id": "tam-x",
        "member_account_ids": ["444455556666"],
        "management_id": "111122223333",
        "mode": 1,
        "customer_name": "Acme",
        "period": {"start": "2026-07-01", "end": "2026-10-01"},
        "report_type": "sbr",
    }
    progress = MagicMock()
    progress.step.return_value = progress
    called = {"n": 0}

    def fake_validate(**kwargs):
        called["n"] += 1
        raise IdentityValidationError("boom", code="not_an_organization")

    with (
        patch.object(orch, "Progress", return_value=progress),
        patch.object(orch, "clear_cache"),
        patch.object(orch, "get_session_for", return_value=MagicMock()),
        patch(
            "agent.pipeline.identity.validate_management_account",
            side_effect=fake_validate,
        ),
        patch.object(orch, "build_tasks") as build_tasks,
        patch.object(orch, "run_collect") as run_collect,
    ):
        orch.run(payload)
        build_tasks.assert_not_called()
        run_collect.assert_not_called()
    assert called["n"] == 1
    progress.fail.assert_called()
