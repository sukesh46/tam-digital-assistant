"""Phase 5 — section plan + fallback contracts (TDD)."""

from __future__ import annotations

from agent.pipeline.build.fallback import SECTION_PLAN, expected_slides_for, fallback_snippet
from agent.pipeline.build.prompts import system_prompt, user_prompt_for_section


def test_section_plan_covers_full_deck() -> None:
    keys = [s.key for s in SECTION_PLAN]
    assert keys[0] == "cover_agenda"
    assert keys[-1] == "closing"
    assert "executive" in keys
    assert "financial" in keys


def test_expected_slides_insufficient_collapses_pairs() -> None:
    # financial with commitments+optimization insufficient -> fewer slides
    n = expected_slides_for(
        "financial",
        {
            "cost": {"status": "ok"},
            "commitments": {"status": "insufficient"},
            "optimization": {"status": "insufficient"},
        },
    )
    assert n >= 2  # section divider + at least cost slides / insuff
    n_ok = expected_slides_for(
        "financial",
        {
            "cost": {"status": "ok"},
            "commitments": {"status": "ok"},
            "optimization": {"status": "ok"},
        },
    )
    assert n_ok > n


def test_fallback_snippet_is_python_calling_helpers() -> None:
    slide_data = {
        "meta": {"customer": "Acme", "period_label": "2026-07 to 2026-09"},
        "cost": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "commitments": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "optimization": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "executive": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "coverage": {"status": "ok", "data": {"rows": []}},
        "support": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "inventory": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "trusted_advisor": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
        "security": {"status": "insufficient", "reason": "r", "how_to_enable": "h", "data": {}},
    }
    code = fallback_snippet("cover_agenda", slide_data)
    assert "slide_cover" in code or "from build_helpers import" in code
    assert "slide_agenda" in code


def test_prompts_mention_customers_and_helpers() -> None:
    sys_p = system_prompt(skill_text="skill body")
    assert "customers" in sys_p.lower()
    assert "run_python" in sys_p or "helper" in sys_p.lower()
    user = user_prompt_for_section(
        name="financial",
        slides=["Monthly spend"],
        section_json={"cost": {"status": "ok"}},
        customer_name="Acme",
        period_label="Q3",
    )
    assert "SECTION: financial" in user
    assert "Acme" in user
