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


def test_validate_allows_resource_label_digits() -> None:
    facts = [
        Fact(
            id="inventory.running_instances",
            text="3 EC2 instances are in the running state.",
            value=Decimal("3"),
            unit="count",
            direction="none",
            source="inventory",
            severity="info",
        )
    ]
    ok, cleaned = validate_insight_numbers(
        "Instance type m5.large and EKS 1.34 appear in inventory.",
        facts,
        data_labels=["m5.large", "EKS 1.34"],
    )
    assert ok is True
    assert "m5.large" in cleaned


def test_validate_rejects_invented_number() -> None:
    facts = [
        Fact(
            id="cost.latest_spend",
            text="Latest monthly spend is $11.0K.",
            value=Decimal("11000"),
            unit="USD",
            direction="none",
            source="cost",
            severity="info",
        )
    ]
    ok, cleaned = validate_insight_numbers("Spend is roughly $390K.", facts)
    assert ok is False
    assert cleaned == facts[0].text


def test_validate_accepts_fact_money_token() -> None:
    facts = [
        Fact(
            id="cost.latest_spend",
            text="Latest monthly spend is $12.3K.",
            value=Decimal("12300"),
            unit="USD",
            direction="none",
            source="cost",
            severity="info",
        )
    ]
    ok, _ = validate_insight_numbers("Latest monthly spend is $12.3K.", facts)
    assert ok is True


def test_years_still_allowed() -> None:
    facts = [
        Fact(
            id="cost.latest_spend",
            text="Latest monthly spend is $1.0K (2026-01).",
            value=Decimal("1000"),
            unit="USD",
            direction="none",
            source="cost",
            severity="info",
        )
    ]
    ok, _ = validate_insight_numbers("In 2026 the account grew.", facts)
    assert ok is True
