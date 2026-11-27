"""Phase 7 — build a deck from fixtures (or Phase 5 slide_data) via Code Interpreter."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.pipeline.build.deck_agent import build_deck
from agent.pipeline.normalise.build_slide_data import build_slide_data

log = logging.getLogger("build_local")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--slide-data",
        type=Path,
        default=None,
        help="Path to slide_data.json (default: fixtures all_ok normalised)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "out" / "phase7" / "qbr.pptx",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="AWS profile for Bedrock/AgentCore (default: env AWS_PROFILE)",
    )
    parser.add_argument(
        "--fallback-only",
        action="store_true",
        help="Skip model; run deterministic recipes in the Code Interpreter",
    )
    parser.add_argument(
        "--allow-model",
        action="store_true",
        help="Override DECK_PREFER_FALLBACK and attempt model snippets",
    )
    args = parser.parse_args(argv)

    if args.slide_data and args.slide_data.is_file():
        slide_data = json.loads(args.slide_data.read_text(encoding="utf-8"))
    else:
        raw = json.loads(
            (
                ROOT
                / "agent"
                / "pipeline"
                / "normalise"
                / "fixtures"
                / "raw_all_ok.json"
            ).read_text(encoding="utf-8")
        )
        slide_data = build_slide_data(
            raw,
            customer_name="Acme Fixture",
            account_ids=["111122223333"],
            period_start="2026-07-01",
            period_end="2026-10-01",
        )

    prefer: bool | None
    if args.fallback_only:
        prefer = True
    elif args.allow_model:
        prefer = False
    else:
        prefer = None  # honour settings.DECK_PREFER_FALLBACK

    result = build_deck(
        slide_data,
        out_pptx=args.out,
        profile=args.profile,
        prefer_fallback=prefer,
    )
    print(json.dumps(result, indent=2))
    # Local open check with python-pptx
    from pptx import Presentation

    prs = Presentation(str(args.out))
    print(f"local_open_ok slides={len(prs.slides)}")
    if len(prs.slides) < 10:
        print("ERROR: expected a multi-slide deck")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
