"""Phase 6 — progress step weights (TDD)."""

from agent.pipeline.progress import STEP_DEFS, percent_for


def test_eight_ui_steps_exact_labels() -> None:
    labels = [s.label for s in STEP_DEFS]
    assert labels == [
        "Checking access and account setup",
        "Collecting cost and commitments",
        "Collecting optimization and Trusted Advisor",
        "Collecting support cases",
        "Collecting inventory and security posture",
        "Normalising data and computing facts",
        "Writing the deck",
        "Publishing your file",
    ]


def test_percent_monotonic() -> None:
    assert percent_for("assume_roles", "running") == 0
    assert percent_for("assume_roles", "done") == 5
    assert percent_for("publish", "done") == 100
