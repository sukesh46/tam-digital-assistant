"""Phase 3 — normaliser fixtures (TDD; no live AWS)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.normalise.schema import SlideData

FIXTURES = Path(__file__).resolve().parents[1] / "agent" / "pipeline" / "normalise" / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_all_ok_fixture_validates() -> None:
    raw = _load("raw_all_ok.json")
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    assert model.cost.status == "ok"
    assert model.meta.customer == "Acme"
    assert "Total" in model.cost.data["monthly"]["series"]
    assert len(model.coverage.data["rows"]) == 8
    # money pre-formatted in table cells
    assert model.cost.data["by_account"]["rows"][0][1].startswith("$")


def test_all_insufficient_fixture() -> None:
    raw = _load("raw_all_insufficient.json")
    slide = build_slide_data(
        raw,
        customer_name="TestCo",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    for section in (
        model.cost,
        model.commitments,
        model.optimization,
        model.trusted_advisor,
        model.support,
        model.inventory,
        model.security,
        model.cross_account,
    ):
        assert section.status == "insufficient"
        assert section.reason
        assert section.how_to_enable
    assert model.executive.status in {"insufficient", "ok"}
    # KPIs may be n/a path — executive can still be ok with n/a values
    assert model.coverage.status == "ok"  # coverage table always present


def test_mixed_partial_accounts() -> None:
    raw = _load("raw_mixed.json")
    slide = build_slide_data(
        raw,
        customer_name="MixedCo",
        account_ids=["111122223333", "444455556666"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    assert model.inventory.status == "ok"
    assert "per_account_status" in model.inventory.data
    assert model.inventory.data["per_account_status"]["444455556666"] != "ok"


def test_malformed_section_becomes_error_not_job_failure() -> None:
    raw = _load("raw_malformed.json")
    slide = build_slide_data(
        raw,
        customer_name="BadCo",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    assert model.cost.status == "error"
    assert model.commitments.status in {"ok", "insufficient", "error"}


def test_slide_data_includes_facts_and_profile() -> None:
    raw = _load("raw_all_ok.json")
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    assert model.cost.facts
    assert any(f.id == "cost.mom_change" for f in model.cost.facts)
    assert model.cost.profile is not None
    assert model.cost.profile.has_data is True
    assert model.cost.profile.period_points == 3


def test_every_ok_section_has_facts() -> None:
    raw = _load("raw_all_ok.json")
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    model = SlideData.model_validate(slide)
    for section in (
        model.cost,
        model.commitments,
        model.optimization,
        model.inventory,
        model.trusted_advisor,
        model.security,
        model.support,
        model.cross_account,
        model.coverage,
    ):
        assert section.facts, f"{section} missing facts"


def test_top_services_bucket_other() -> None:
    raw = _load("raw_all_ok.json")
    # Inject many services
    months = ["2026-07", "2026-08", "2026-09"]
    series = {f"Svc{i}": [float(i), float(i), float(i)] for i in range(1, 8)}
    raw["cost"]["data"]["by_service_raw"] = {"categories": months, "series": series}
    slide = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )
    keys = list(slide["cost"]["data"]["by_service"]["series"].keys())
    assert "Other" in keys
    assert len(keys) <= 6  # top 5 + Other
