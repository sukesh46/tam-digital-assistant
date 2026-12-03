"""Phase 4 — Mode 1/2 validation layers (a)(b) (TDD; no AWS)."""

from __future__ import annotations

import pytest

from backend.api.portfolio import CustomerRef
from backend.api.validate import ValidationError, validate_job_payload

ACME = CustomerRef(
    customer_id="cust-acme",
    customer_name="Acme",
    management_id="111111111111",
    member_account_ids=["222222222222", "333333333333"],
)
BETA = CustomerRef(
    customer_id="cust-beta",
    customer_name="Beta",
    management_id="444444444444",
    member_account_ids=["555555555555"],
)
STANDALONE = CustomerRef(
    customer_id="cust-solo",
    customer_name="Solo",
    management_id=None,
    member_account_ids=["666666666666"],
)


def test_mode2_members_only() -> None:
    out = validate_job_payload(
        customer_id="cust-acme",
        management_id=None,
        member_account_ids=["222222222222"],
        period_start="2026-07",
        period_end="2026-09",
        customer_name="Acme",
        customers=[ACME],
    )
    assert out["mode"] == 2
    assert out["management_id"] is None
    assert out["member_account_ids"] == ["222222222222"]
    assert out["period"]["start"] == "2026-07-01"
    assert out["period"]["end"] == "2026-10-01"


def test_mode1_management_plus_members() -> None:
    out = validate_job_payload(
        customer_id="cust-acme",
        management_id="111111111111",
        member_account_ids=["222222222222", "333333333333"],
        period_start="2026-07-01",
        period_end="2026-10-01",
        customer_name="Acme",
        customers=[ACME],
    )
    assert out["mode"] == 1
    assert out["management_id"] == "111111111111"


def test_management_only_rejected() -> None:
    with pytest.raises(ValidationError, match="Add at least one member account") as exc:
        validate_job_payload(
            customer_id="cust-acme",
            management_id="111111111111",
            member_account_ids=[],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )
    assert exc.value.http_status == 400


def test_both_empty_rejected() -> None:
    with pytest.raises(ValidationError, match="Select at least one account") as exc:
        validate_job_payload(
            customer_id="cust-acme",
            management_id=None,
            member_account_ids=[],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )
    assert exc.value.http_status == 400


def test_rejects_21_members() -> None:
    members = [f"{i:012d}" for i in range(21)]
    cust = CustomerRef(
        customer_id="cust-big",
        customer_name="Big",
        management_id=None,
        member_account_ids=members,
    )
    with pytest.raises(ValidationError, match="20"):
        validate_job_payload(
            customer_id="cust-big",
            management_id=None,
            member_account_ids=members,
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Big",
            customers=[cust],
            max_accounts=20,
        )


def test_rejects_duplicate_members() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        validate_job_payload(
            customer_id="cust-acme",
            management_id=None,
            member_account_ids=["222222222222", "222222222222"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )


def test_rejects_non_12_digit() -> None:
    with pytest.raises(ValidationError, match="12 digits"):
        validate_job_payload(
            customer_id="cust-acme",
            management_id=None,
            member_account_ids=["123"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )


def test_customer_not_in_portfolio_403() -> None:
    with pytest.raises(ValidationError, match="portfolio") as exc:
        validate_job_payload(
            customer_id="cust-other",
            management_id=None,
            member_account_ids=["222222222222"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )
    assert exc.value.http_status == 403


def test_member_outside_customer_portfolio() -> None:
    with pytest.raises(ValidationError) as exc:
        validate_job_payload(
            customer_id="cust-acme",
            management_id=None,
            member_account_ids=["999999999999"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )
    assert exc.value.http_status == 403
    assert "999999999999" in str(exc.value)


def test_typed_member_allowed_when_flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    import backend.api.validate as validate_mod

    base = validate_mod.load_settings()
    monkeypatch.setattr(
        validate_mod,
        "load_settings",
        lambda: replace(base, ALLOW_TYPED_MEMBER_ACCOUNTS="1"),
    )
    out = validate_mod.validate_job_payload(
        customer_id="cust-acme",
        management_id=None,
        member_account_ids=["999999999999"],
        period_start="2026-07",
        period_end="2026-09",
        customer_name="Acme",
        customers=[ACME],
    )
    assert out["member_account_ids"] == ["999999999999"]


def test_management_must_match_customer_management_id() -> None:
    with pytest.raises(ValidationError, match="management") as exc:
        validate_job_payload(
            customer_id="cust-acme",
            management_id="222222222222",  # a member, not management
            member_account_ids=["333333333333"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME],
        )
    assert exc.value.http_status == 400


def test_rejects_mixed_customers() -> None:
    with pytest.raises(ValidationError, match="555555555555") as exc:
        validate_job_payload(
            customer_id="cust-acme",
            management_id=None,
            member_account_ids=["222222222222", "555555555555"],
            period_start="2026-07",
            period_end="2026-09",
            customer_name="Acme",
            customers=[ACME, BETA],
        )
    assert exc.value.http_status == 400


def test_standalone_customer_mode2_ok() -> None:
    out = validate_job_payload(
        customer_id="cust-solo",
        management_id=None,
        member_account_ids=["666666666666"],
        period_start="2026-07",
        period_end="2026-09",
        customer_name="Solo",
        customers=[STANDALONE],
    )
    assert out["mode"] == 2
