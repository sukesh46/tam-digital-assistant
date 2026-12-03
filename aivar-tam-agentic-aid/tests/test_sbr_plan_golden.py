"""Phase 5 — golden snapshot of today's SBR plan (write BEFORE refactor)."""

from __future__ import annotations

import json
from pathlib import Path

from agent.pipeline.build.plan import build_plan
from agent.pipeline.normalise.build_slide_data import build_slide_data

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "agent/pipeline/normalise/fixtures/raw_all_ok.json"

# Captured from build_plan on feat/phase-4 / pre-Phase-5 SECTION_PLAN.
# Do not change without an explicit SBR deck-structure change.
GOLDEN_SECTION_KEYS = [
    "cover_agenda",
    "executive",
    "engagements",
    "financial",
    "operational",
    "trusted_advisor",
    "support_detail",
    "recommendations",
    "closing",
]

GOLDEN_SLIDE_TITLES = {
    "cover_agenda": ["Cover", "Agenda"],
    "executive": ["Section: Executive Overview", "Executive KPIs", "Data coverage"],
    "engagements": ["Section: Engagements", "Support by category"],
    "financial": [
        "Section: Financial Analysis",
        "Monthly spend",
        "Spend by service",
        "Spend by account",
        "Commitments",
        "Optimization",
    ],
    "operational": [
        "Section: Operational Analysis",
        "EC2 inventory",
        "Databases and Kubernetes",
    ],
    "trusted_advisor": [
        "Section: Trusted Advisor",
        "TA by category",
        "Flagged checks",
        "Security posture",
    ],
    "support_detail": [
        "Section: Support Analysis",
        "Cases by severity",
        "Recent cases",
    ],
    "recommendations": ["Recommendations and next steps"],
    "closing": ["Thank you"],
}


def _slide() -> dict:
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    return build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-10-01",
    )


def test_sbr_build_plan_section_order_and_titles_unchanged() -> None:
    plan = build_plan(_slide())
    assert [s.key for s in plan] == GOLDEN_SECTION_KEYS
    for section in plan:
        assert [p.title for p in section.slides] == GOLDEN_SLIDE_TITLES[section.key]


def test_sbr_via_report_type_matches_default_build_plan() -> None:
    """After Phase 5 registry, report_type=sbr must equal legacy build_plan()."""
    from agent.pipeline.reports import build_plan_for

    slide = _slide()
    legacy = build_plan(slide)
    sbr = build_plan_for("sbr", slide)
    assert [s.key for s in legacy] == [s.key for s in sbr]
    assert [[p.title for p in s.slides] for s in legacy] == [
        [p.title for p in s.slides] for s in sbr
    ]
