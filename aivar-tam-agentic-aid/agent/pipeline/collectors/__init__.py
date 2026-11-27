"""Deterministic AWS collectors."""

from agent.pipeline.collectors.base import Result, classify_client_error, guarded
from agent.pipeline.collectors.registry import (
    PAYER_KEYS,
    PER_ACCOUNT_KEYS,
    SOURCE_KEYS,
    SOURCES,
    scope_for,
)

__all__ = [
    "Result",
    "classify_client_error",
    "guarded",
    "SOURCES",
    "SOURCE_KEYS",
    "PAYER_KEYS",
    "PER_ACCOUNT_KEYS",
    "scope_for",
]
