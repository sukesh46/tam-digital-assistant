"""Phase 7 — slide plan decides forms in code (TDD)."""

from __future__ import annotations

from agent.pipeline.build.plan import build_plan, plan_as_prompt_lines
from agent.pipeline.normalise.build_slide_data import build_slide_data
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_plan_covers_all_sections_with_forms() -> None:
    raw = json.loads(
        (
            ROOT
            / "agent/pipeline/normalise/fixtures/raw_all_ok.json"
        ).read_text(encoding="utf-8")
    )
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-10-01",
    )
    plan = build_plan(slide)
    keys = [s.key for s in plan]
    assert keys[0] == "cover_agenda"
    assert keys[-1] == "closing"
    assert all(s.slides for s in plan)
    assert all(p.form in {"chart", "table", "kpi", "text"} for s in plan for p in s.slides)
    # Cover/agenda are text layouts
    assert plan[0].slides[0].form == "text"
    lines = plan_as_prompt_lines(plan[3])  # financial
    assert any("[" in line for line in lines)


def test_insufficient_sections_plan_to_text() -> None:
    slide = {
        "meta": {"customer": "X", "period_label": "Q3"},
        "cost": {"status": "insufficient", "reason": "r", "data": {}, "profile": {"has_data": False}},
        "commitments": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "optimization": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "executive": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "coverage": {"status": "ok", "data": {"rows": []}, "profile": {"has_data": True, "row_count": 1}},
        "support": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "inventory": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "trusted_advisor": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
        "security": {"status": "insufficient", "data": {}, "profile": {"has_data": False}},
    }
    plan = build_plan(slide)
    financial = next(s for s in plan if s.key == "financial")
    # Non-section slides under insufficient cost should be text
    assert all(
        p.form == "text" or p.title.lower().startswith("section:")
        for p in financial.slides
    )
