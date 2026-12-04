"""Sources and report types: the one pure-Python catalogue shared by the API Lambda
(which ships only ``backend`` and ``config``) and the agent runtime.

Keep this module free of third-party and ``agent`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Scope = Literal["payer", "per-account"]
ReportTypeId = Literal["sbr", "qbr"]


@dataclass(frozen=True)
class SourceSpec:
    key: str
    label: str
    scope: Scope


SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec("cost", "Cost Explorer", "payer"),
    SourceSpec("commitments", "Commitments", "payer"),
    SourceSpec("optimization", "Cost Optimization Hub", "payer"),
    SourceSpec("trusted_advisor", "Trusted Advisor", "per-account"),
    SourceSpec("support", "Support cases", "per-account"),
    SourceSpec("inventory", "Inventory", "per-account"),
    SourceSpec("security", "Security posture", "per-account"),
    SourceSpec("cross_account", "Cross-account references", "per-account"),
)

SOURCE_KEYS: tuple[str, ...] = tuple(s.key for s in SOURCES)
PAYER_KEYS: tuple[str, ...] = tuple(s.key for s in SOURCES if s.scope == "payer")
PER_ACCOUNT_KEYS: tuple[str, ...] = tuple(
    s.key for s in SOURCES if s.scope == "per-account"
)


def scope_for(key: str) -> Scope:
    for s in SOURCES:
        if s.key == key:
            return s.scope
    raise KeyError(key)


VALID_REPORT_TYPES: frozenset[str] = frozenset({"sbr", "qbr"})
DEFAULT_REPORT_TYPE: ReportTypeId = "sbr"

# What each report actually presents. The SBR deck has no network or cross-account
# slides, so it never pays for that collection. The QBR presents every source.
REPORT_SOURCES: dict[str, tuple[str, ...]] = {
    "sbr": tuple(k for k in SOURCE_KEYS if k != "cross_account"),
    "qbr": tuple(SOURCE_KEYS),
}


def normalize_report_type(value: str | None) -> ReportTypeId:
    """Default sbr. Reject unknown values (callers map to invalid_report_type)."""
    if value is None or str(value).strip() == "":
        return DEFAULT_REPORT_TYPE
    raw = str(value).strip().lower()
    if raw not in VALID_REPORT_TYPES:
        raise ValueError(raw)
    return raw  # type: ignore[return-value]


def sources_for(report_type: str | None) -> tuple[str, ...]:
    """Source keys collected and reported for this report type (registry order)."""
    return REPORT_SOURCES[normalize_report_type(report_type)]


def excluded_sources_for(report_type: str | None) -> tuple[str, ...]:
    keep = set(sources_for(report_type))
    return tuple(k for k in SOURCE_KEYS if k not in keep)


def source_totals_for(
    report_type: str | None, *, member_count: int, has_management: bool
) -> dict[str, int]:
    """Units each collected source needs: one per member, or one for the payer
    (Mode 1) on payer-scoped sources."""
    return {
        k: 1 if (has_management and k in PAYER_KEYS) else int(member_count)
        for k in sources_for(report_type)
    }
