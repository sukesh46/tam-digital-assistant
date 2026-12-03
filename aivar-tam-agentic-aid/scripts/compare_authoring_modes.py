#!/usr/bin/env python3
"""Compare DECK_AUTHORING_MODE=spec vs snippets on identical fixtures (offline).

Uses FakeGateway for the spec path and records structural metrics only
(no live model calls). Prints a JSON summary for the Phase 6 report.

Usage:
  python scripts/compare_authoring_modes.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from agent.llm.authoring import author_deck_spec, fallback_spec_for
    from agent.llm.fake import FakeGateway
    from agent.pipeline.build.fallback import SECTION_PLAN, expected_slides_for
    from agent.pipeline.normalise.build_slide_data import build_slide_data
    from agent.pipeline.reports import build_plan_for

    raw = json.loads(
        (ROOT / "agent/pipeline/normalise/fixtures/raw_all_ok.json").read_text(
            encoding="utf-8"
        )
    )
    slide_data = build_slide_data(
        raw,
        customer_name="Acme",
        account_ids=["111122223333", "444455556666"],
        period_start="2026-07-01",
        period_end="2026-10-01",
    )

    results: dict = {"fixture": "raw_all_ok.json", "modes": {}}

    # --- snippets metrics (deterministic plan / fallback, no model) ---
    t0 = time.perf_counter()
    plan = build_plan_for("sbr", slide_data)
    expected = sum(expected_slides_for(s.key, slide_data) for s in plan)
    snippet_ms = (time.perf_counter() - t0) * 1000
    results["modes"]["snippets"] = {
        "first_attempt_success_rate": None,  # requires live model
        "retries": 0,
        "fallback_rate": 1.0,  # offline compare uses fallback snippets
        "latency_ms": round(snippet_ms, 2),
        "tokens": None,
        "cost": None,
        "planned_sections": len(plan),
        "expected_slides": expected,
        "section_keys": [s.key for s in SECTION_PLAN],
    }

    # --- spec metrics via FakeGateway → validated canned / fallback ---
    canned = fallback_spec_for("sbr", slide_data).model_dump()
    gw = FakeGateway(json_responses=[canned])
    t1 = time.perf_counter()
    spec = author_deck_spec(slide_data, report_type="sbr", gateway=gw)
    spec_ms = (time.perf_counter() - t1) * 1000
    results["modes"]["spec"] = {
        "first_attempt_success_rate": 1.0 if len(gw.calls) == 1 else 0.0,
        "retries": max(0, len(gw.calls) - 1),
        "fallback_rate": 0.0 if len(gw.calls) == 1 else 1.0,
        "latency_ms": round(spec_ms, 2),
        "tokens": None,
        "cost": None,
        "spec_slides": len(spec.slides),
        "gateway_calls": len(gw.calls),
    }

    # QBR too
    gw_q = FakeGateway(
        json_responses=[fallback_spec_for("qbr", slide_data).model_dump()]
    )
    qspec = author_deck_spec(slide_data, report_type="qbr", gateway=gw_q)
    results["modes"]["spec_qbr"] = {
        "spec_slides": len(qspec.slides),
        "gateway_calls": len(gw_q.calls),
        "first_attempt_success_rate": 1.0 if len(gw_q.calls) == 1 else 0.0,
    }

    results["note"] = (
        "Offline FakeGateway comparison. Live first-attempt / token / cost "
        "metrics require a configured LLM gateway; flip DECK_AUTHORING_MODE "
        "after reviewing live numbers."
    )
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
