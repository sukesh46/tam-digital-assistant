"""Phase 3 — money / percent formatting (TDD)."""

from agent.pipeline.normalise.formatters import format_money, format_pct


def test_format_money_thousands_and_millions() -> None:
    assert format_money(12_300) == "$12.3K"
    assert format_money(1_200_000) == "$1.2M"
    assert format_money(999.4) == "$999"
    assert format_money(0) == "$0"


def test_format_pct_one_decimal() -> None:
    assert format_pct(10) == "10.0%"
    assert format_pct(10.56) == "10.6%"
