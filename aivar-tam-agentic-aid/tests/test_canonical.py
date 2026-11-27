"""Phase 3 — canonical tables (TDD)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from agent.pipeline.normalise.canonical import build_canonical

FIXTURES = Path(__file__).resolve().parents[1] / "agent" / "pipeline" / "normalise" / "fixtures"


def test_canonical_cost_uses_decimal_and_none_not_zero() -> None:
    raw = json.loads((FIXTURES / "raw_all_ok.json").read_text(encoding="utf-8"))
    tables = build_canonical(raw, account_ids=["111122223333"])
    monthly = tables["cost.monthly"]
    assert monthly
    assert isinstance(monthly[0]["amount"], Decimal)
    assert monthly[0]["month"] == "2026-07"
    assert monthly[0]["account_id"] is None  # payer/aggregate series


def test_canonical_insufficient_yields_empty_tables() -> None:
    raw = json.loads((FIXTURES / "raw_all_insufficient.json").read_text(encoding="utf-8"))
    tables = build_canonical(raw, account_ids=["111122223333"])
    assert tables["cost.monthly"] == []
    assert tables["support.cases"] == []


def test_canonical_preserves_missing_as_none() -> None:
    raw = {
        "cost": {
            "status": "ok",
            "data": {
                "monthly": {
                    "categories": ["2026-07", "2026-08"],
                    "series": {"Total": [100.0, None]},
                }
            },
        }
    }
    tables = build_canonical(raw, account_ids=["111122223333"])
    amounts = [r["amount"] for r in tables["cost.monthly"]]
    assert amounts[0] == Decimal("100.0")
    assert amounts[1] is None
