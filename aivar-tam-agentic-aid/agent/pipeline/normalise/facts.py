"""Deterministic facts engine (C11): numbers the deck is allowed to state."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any, Literal

from agent.pipeline.normalise.formatters import format_money, format_pct

Direction = Literal["up", "down", "flat", "none"]
Severity = Literal["info", "watch", "act"]

# Tunable in one place (v2 §13.3).
MOM_THRESHOLDS = {
    "flat_max": Decimal("2"),
    "watch_max": Decimal("10"),
}

# Capture the numeric token; allow currency/unit suffixes (K, M, %) without
# truncating decimals (e.g. "$11.0K" -> "11.0").
_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?)(?:[KkMm%])?"
)


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    value: Decimal | None
    unit: str
    direction: Direction
    source: str
    severity: Severity

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.value is not None:
            d["value"] = str(self.value)
        return d


def classify_mom(pct: Decimal) -> Direction:
    """Direction only: flat under flat_max, else up/down by sign."""
    if abs(pct) < MOM_THRESHOLDS["flat_max"]:
        return "flat"
    return "up" if pct > 0 else "down"


def mom_severity(pct: Decimal) -> Severity:
    mag = abs(pct)
    if mag < MOM_THRESHOLDS["flat_max"]:
        return "info"
    if mag < MOM_THRESHOLDS["watch_max"]:
        return "watch"
    return "act"


def build_cost_facts(
    *,
    monthly_totals: list[Decimal | None],
    months: list[str],
) -> list[Fact]:
    facts: list[Fact] = []
    if not monthly_totals:
        return facts

    latest_idx = None
    for i in range(len(monthly_totals) - 1, -1, -1):
        if monthly_totals[i] is not None:
            latest_idx = i
            break
    if latest_idx is None:
        return facts

    latest = monthly_totals[latest_idx]
    assert latest is not None
    month_label = months[latest_idx] if latest_idx < len(months) else ""
    suffix = f" ({month_label})" if month_label else ""
    facts.append(
        Fact(
            id="cost.latest_spend",
            text=f"Latest monthly spend is {format_money(float(latest))}{suffix}.",
            value=latest,
            unit="USD",
            direction="none",
            source="cost",
            severity="info",
        )
    )

    prev = None
    for i in range(latest_idx - 1, -1, -1):
        if monthly_totals[i] is not None and monthly_totals[i] != 0:
            prev = monthly_totals[i]
            break
    if prev is None or prev == 0:
        return facts

    mom = (latest - prev) * Decimal(100) / prev
    direction = classify_mom(mom)
    if direction == "flat":
        text = (
            f"Spend was roughly flat month over month "
            f"({format_pct(float(mom))}), at {format_money(float(latest))}."
        )
    else:
        verb = "rose" if direction == "up" else "fell"
        text = (
            f"Spend {verb} {format_pct(float(abs(mom)))} month over month, "
            f"to {format_money(float(latest))}."
        )
    facts.append(
        Fact(
            id="cost.mom_change",
            text=text,
            value=mom.quantize(Decimal("0.1")),
            unit="%",
            direction=direction,
            source="cost",
            severity=mom_severity(mom),
        )
    )
    return facts


def extract_numeric_tokens(text: str) -> set[str]:
    return {m.group(1).replace(",", "") for m in _NUM_RE.finditer(text or "")}


def _fact_allowlist(facts: list[Fact]) -> set[str]:
    allowed: set[str] = set()
    for fact in facts:
        allowed |= extract_numeric_tokens(fact.text)
        if fact.value is not None:
            allowed.add(str(fact.value))
            s = str(fact.value)
            if "." in s:
                allowed.add(s.rstrip("0").rstrip("."))
    return {a for a in allowed if a not in {"", "-", "."}}


def validate_insight_numbers(
    text: str,
    facts: list[Fact],
) -> tuple[bool, str]:
    """Return (ok, text). On hallucination, replace with the first fact text."""
    allowed = _fact_allowlist(facts)
    found = extract_numeric_tokens(text)
    found = {n for n in found if not re.fullmatch(r"20\d{2}", n)}
    if found <= allowed:
        return True, text
    if facts:
        return False, facts[0].text
    return False, ""
