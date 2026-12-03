"""Collector source registry (keys, scope, labels)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Scope = Literal["payer", "per-account"]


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
