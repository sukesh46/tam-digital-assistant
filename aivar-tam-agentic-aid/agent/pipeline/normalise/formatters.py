"""Deterministic display formatters for slide-ready values."""

from __future__ import annotations


def format_money(value: float | int) -> str:
    amount = float(value)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    if amount >= 1_000_000:
        return f"{sign}${amount / 1_000_000:.1f}M"
    if amount >= 1_000:
        return f"{sign}${amount / 1_000:.1f}K"
    if amount >= 100:
        return f"{sign}${amount:.0f}"
    if amount == 0:
        return "$0"
    return f"{sign}${amount:.2f}"


def format_pct(value: float | int) -> str:
    return f"{float(value):.1f}%"
