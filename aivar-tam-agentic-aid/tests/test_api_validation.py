"""Phase 6 — API job validation (TDD; no AWS)."""

from __future__ import annotations

import pytest

from backend.api.models import validate_job_request


def test_rejects_more_than_20_accounts() -> None:
    ids = [f"{i:012d}" for i in range(21)]
    with pytest.raises(ValueError, match="20"):
        validate_job_request(
            account_ids=ids,
            period_start="2026-07-01",
            period_end="2026-10-01",
            customer_name="Acme",
            portfolio_ids=ids,
        )


def test_rejects_duplicates() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        validate_job_request(
            account_ids=["111122223333", "111122223333"],
            period_start="2026-07-01",
            period_end="2026-10-01",
            customer_name="Acme",
            portfolio_ids=["111122223333"],
        )


def test_rejects_outside_portfolio() -> None:
    with pytest.raises(PermissionError) as exc:
        validate_job_request(
            account_ids=["111122223333", "999988887777"],
            period_start="2026-07-01",
            period_end="2026-10-01",
            customer_name="Acme",
            portfolio_ids=["111122223333"],
        )
    assert "999988887777" in str(exc.value)


def test_rejects_non_12_digit() -> None:
    with pytest.raises(ValueError, match="12"):
        validate_job_request(
            account_ids=["123"],
            period_start="2026-07-01",
            period_end="2026-10-01",
            customer_name="Acme",
            portfolio_ids=["123"],
        )


def test_accepts_valid() -> None:
    out = validate_job_request(
        account_ids=["111122223333"],
        period_start="2026-07-01",
        period_end="2026-10-01",
        customer_name="  Acme Co  ",
        portfolio_ids=["111122223333", "444455556666"],
    )
    assert out["customer_name"] == "Acme Co"
    assert out["account_ids"] == ["111122223333"]
