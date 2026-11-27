"""Phase 3 — collector registry."""

from __future__ import annotations

from agent.pipeline.collectors.registry import (
    PAYER_KEYS,
    PER_ACCOUNT_KEYS,
    SOURCE_KEYS,
    SOURCES,
    scope_for,
)


def test_seven_sources_split_by_scope() -> None:
    assert len(SOURCE_KEYS) == 7
    assert len(SOURCES) == 7
    assert set(PAYER_KEYS) | set(PER_ACCOUNT_KEYS) == set(SOURCE_KEYS)
    assert scope_for("cost") == "payer"
    assert scope_for("inventory") == "per-account"
