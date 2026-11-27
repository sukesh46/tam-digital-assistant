"""Phase 3 — facts engine and numeric allowlist validator (TDD)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from agent.pipeline.normalise.facts import (
    Fact,
    MOM_THRESHOLDS,
    build_cost_facts,
    classify_mom,
    extract_numeric_tokens,
    mom_severity,
    validate_insight_numbers,
)


def test_classify_mom_thresholds() -> None:
    assert classify_mom(Decimal("0")) == "flat"
    assert classify_mom(Decimal("1.9")) == "flat"
    assert classify_mom(Decimal("-1.5")) == "flat"
    assert classify_mom(Decimal("2.0")) == "up"
    assert classify_mom(Decimal("-2.0")) == "down"
    assert mom_severity(Decimal("1.9")) == "info"
    assert mom_severity(Decimal("2.0")) == "watch"
    assert mom_severity(Decimal("9.9")) == "watch"
    assert mom_severity(Decimal("10.0")) == "act"
    assert mom_severity(Decimal("-12")) == "act"
    assert MOM_THRESHOLDS["flat_max"] == Decimal("2")
    assert MOM_THRESHOLDS["watch_max"] == Decimal("10")


def test_build_cost_facts_from_monthly_totals() -> None:
    facts = build_cost_facts(
        monthly_totals=[Decimal("10000"), Decimal("12000"), Decimal("11000")],
        months=["2026-07", "2026-08", "2026-09"],
    )
    ids = {f.id for f in facts}
    assert "cost.latest_spend" in ids
    assert "cost.mom_change" in ids
    mom = next(f for f in facts if f.id == "cost.mom_change")
    assert mom.unit == "%"
    assert mom.direction in {"up", "down", "flat"}
    assert "$" in mom.text or "Spend" in mom.text


def test_extract_and_validate_insight_numbers() -> None:
    facts = [
        Fact(
            id="cost.mom_change",
            text="Spend fell 8.3% month over month, to $11.0K.",
            value=Decimal("-8.3"),
            unit="%",
            direction="down",
            source="cost",
            severity="watch",
        )
    ]
    assert extract_numeric_tokens("Spend fell 8.3% month over month, to $11.0K.") == {
        "8.3",
        "11.0",
    }
    ok, cleaned = validate_insight_numbers(
        "Spend fell 8.3% month over month, to $11.0K.",
        facts,
    )
    assert ok is True
    assert "8.3" in cleaned

    ok2, cleaned2 = validate_insight_numbers(
        "Spend rose roughly 4%, around $390K.",
        facts,
    )
    assert ok2 is False
    assert cleaned2 == facts[0].text


def test_build_cost_facts_empty() -> None:
    assert build_cost_facts(monthly_totals=[], months=[]) == []
