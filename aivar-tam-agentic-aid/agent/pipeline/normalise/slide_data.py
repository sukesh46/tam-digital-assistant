"""v2 entrypoint: raw envelopes -> validated slide_data (facts + profiles)."""

from __future__ import annotations

from typing import Any

from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.normalise.canonical import build_canonical


def build_slide_data_v2(
    raw: dict[str, Any],
    *,
    customer_name: str,
    account_ids: list[str],
    period_start: str,
    period_end: str,
    sources: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Full normalise path used by the orchestrator.

    Builds canonical tables first (audit + facts), then slide-ready output.
    """
    tables = build_canonical(raw, account_ids=account_ids)
    slide = build_slide_data(
        raw,
        customer_name=customer_name,
        account_ids=account_ids,
        period_start=period_start,
        period_end=period_end,
        **({} if sources is None else {"sources": tuple(sources)}),
    )
    # Preserve tables alongside validated slide_data for callers/tests.
    slide["_canonical"] = tables
    return slide
