"""Facts must be derived from the canonical (account-stamped) tables (D6)."""

from __future__ import annotations

import importlib
import json
from decimal import Decimal
from pathlib import Path

# The package re-exports a function with the module's name; import the module itself.
bsd = importlib.import_module("agent.pipeline.normalise.build_slide_data")
from agent.pipeline.normalise.canonical import empty_tables
from agent.pipeline.normalise.facts import build_security_facts

FIXTURES = Path(bsd.__file__).resolve().parent / "fixtures"


def _raw() -> dict:
    return json.loads((FIXTURES / "raw_all_ok.json").read_text(encoding="utf-8"))


def _build(monkeypatch, tables: dict) -> dict:
    monkeypatch.setattr(bsd, "build_canonical", lambda raw, account_ids, **kw: tables)
    return bsd.build_slide_data(
        _raw(),
        customer_name="Acme",
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-09-30",
    )


def _fact(slide: dict, section: str, fact_id: str) -> dict:
    return next(f for f in slide[section]["facts"] if f["id"] == fact_id)


def test_inventory_facts_come_from_canonical_tables(monkeypatch) -> None:
    tables = empty_tables()
    tables["inventory.ec2"] = [
        {"account_id": "111122223333", "region": "us-east-1", "instance_id": f"i-{n}",
         "instance_type": "m5.large", "state": "running"}
        for n in range(37)
    ]
    slide = _build(monkeypatch, tables)
    assert _fact(slide, "inventory", "inventory.running_instances")["value"] == "37"


def test_optimization_count_is_not_capped_by_presentation_rows(monkeypatch) -> None:
    tables = empty_tables()
    tables["optimization.recs"] = [
        {"account_id": "111122223333", "recommendation_id": f"r{n}", "action": "Rightsize",
         "resource": "Ec2Instance", "resource_id": f"i-{n}", "region": "us-east-1",
         "monthly_savings": Decimal("10")}
        for n in range(25)
    ]
    slide = _build(monkeypatch, tables)
    assert _fact(slide, "optimization", "optimization.recommendation_count")["value"] == "25"
    assert _fact(slide, "optimization", "optimization.total_monthly_savings")["value"] == "250"


def test_support_facts_come_from_canonical_tables(monkeypatch) -> None:
    tables = empty_tables()
    tables["support.cases"] = [
        {"account_id": "111122223333", "case_id": f"c{n}", "subject": "x",
         "status": "opened" if n < 3 else "resolved", "severity": "high", "category": "technical"}
        for n in range(8)
    ]
    slide = _build(monkeypatch, tables)
    assert _fact(slide, "support", "support.case_count")["value"] == "8"
    assert _fact(slide, "support", "support.open_count")["value"] == "3"


def test_security_unknown_root_status_is_not_counted_as_missing_mfa() -> None:
    rows = [
        ["111111111111", "0", "false", "present", "3"],   # MFA genuinely off
        ["222222222222", "—", "unknown", "present", "1"],  # status unknown
        ["333333333333", "1", "false", "present", "2"],
    ]
    facts = {f.id: f for f in build_security_facts(iam_rows=rows)}
    assert facts["security.accounts_without_root_mfa"].value == Decimal(1)
    unknown = facts["security.root_status_unknown"]
    assert unknown.value == Decimal(1)
    assert unknown.accounts == ("222222222222",)
