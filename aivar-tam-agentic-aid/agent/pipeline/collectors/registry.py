"""Collector source registry (keys, scope, labels).

The catalogue lives in ``config.report_catalog`` so the API Lambda can import it
without the agent package; this module keeps the historical import path.
"""

from __future__ import annotations

from config.report_catalog import (  # noqa: F401
    PAYER_KEYS,
    PER_ACCOUNT_KEYS,
    SOURCE_KEYS,
    SOURCES,
    Scope,
    SourceSpec,
    scope_for,
)
