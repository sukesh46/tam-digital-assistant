"""Phase 5 — run collectors via assumed read-only role; write slide_data.json."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.pipeline.collectors.commitments import collect_commitments
from agent.pipeline.collectors.cost_explorer import collect_cost
from agent.pipeline.collectors.cost_opt_hub import collect_optimization
from agent.pipeline.collectors.iam_security import collect_security
from agent.pipeline.collectors.inventory import collect_inventory
from agent.pipeline.collectors.support_cases import collect_support
from agent.pipeline.collectors.trusted_advisor import collect_trusted_advisor
from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.collectors.aws_calls import make_client
from agent.pipeline.session_factory import clear_cache, get_session_for
from config.settings import load_settings

log = logging.getLogger("collect_local")


def _result_to_dict(result) -> dict:
    return {
        "status": result.status,
        "reason": result.reason,
        "how_to_enable": result.how_to_enable,
        "data": result.data,
        "per_account": result.per_account,
    }


def default_period() -> tuple[date, date]:
    """Previous calendar quarter relative to today (UTC)."""
    today = date.today()
    q = (today.month - 1) // 3  # 0-based quarter index of current quarter
    if q == 0:
        start = date(today.year - 1, 10, 1)
        end = date(today.year, 1, 1)
    else:
        start_month = (q - 1) * 3 + 1
        start = date(today.year, start_month, 1)
        end_month = q * 3 + 1
        end = date(today.year, end_month, 1)
    return start, end


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--customer-name", default="Test customer")
    parser.add_argument("--tam-id", default=settings.DEFAULT_TAM_ID)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "out" / "phase5")
    args = parser.parse_args(argv)

    account_id = args.account_id.strip()
    if not account_id.isdigit() or len(account_id) != 12:
        print("account-id must be 12 digits")
        return 2

    start, end = default_period()
    clear_cache()
    log.info(
        "phase5_collect account=****%s period=%s..%s role=%s",
        account_id[-4:],
        start,
        end,
        settings.READONLY_ROLE_NAME,
    )

    session = get_session_for(account_id, args.tam_id)
    # Prove we are on the read-only role
    ident = session.client("sts", region_name=settings.AWS_REGION).get_caller_identity()
    log.info("assumed_arn_type=%s", ident.get("Arn", "").split(":")[-1][:80])

    def ce():
        return make_client(session, "ce", region_name=settings.CE_REGION)

    def sp():
        return make_client(session, "savingsplans", region_name=settings.CE_REGION)

    def coh():
        return make_client(
            session, "cost-optimization-hub", region_name=settings.COH_REGION
        )

    def support(_aid: str):
        return make_client(session, "support", region_name=settings.SUPPORT_REGION)

    def ta(_aid: str):
        return make_client(
            session, "trustedadvisor", region_name=settings.TRUSTED_ADVISOR_REGION
        )

    def iam(_aid: str):
        return make_client(session, "iam", region_name=settings.AWS_REGION)

    def sess_for(aid: str):
        return get_session_for(aid, args.tam_id)

    raw = {
        "cost": _result_to_dict(
            collect_cost(
                client_factory=ce,
                account_ids=[account_id],
                start=start,
                end=end,
            )
        ),
        "commitments": _result_to_dict(
            collect_commitments(
                ce_client_factory=ce,
                sp_client_factory=sp,
                start=start,
                end=end,
            )
        ),
        "optimization": _result_to_dict(collect_optimization(client_factory=coh)),
        "trusted_advisor": _result_to_dict(
            collect_trusted_advisor(
                ta_client_factory=ta,
                support_client_factory=support,
                account_ids=[account_id],
            )
        ),
        "support": _result_to_dict(
            collect_support(
                client_factory=support,
                account_ids=[account_id],
                after=datetime(start.year, start.month, start.day, tzinfo=timezone.utc),
            )
        ),
        "inventory": _result_to_dict(
            collect_inventory(
                session_factory=sess_for,
                account_ids=[account_id],
                home_region=settings.AWS_REGION,
            )
        ),
        "security": _result_to_dict(
            collect_security(client_factory=iam, account_ids=[account_id])
        ),
    }

    slide = build_slide_data(
        raw,
        customer_name=args.customer_name,
        account_ids=[account_id],
        period_start=start.isoformat(),
        period_end=end.isoformat(),
    )

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "raw.json"
    slide_path = out_dir / "slide_data.json"
    raw_path.write_text(json.dumps(raw, indent=2, default=str), encoding="utf-8")
    slide_path.write_text(json.dumps(slide, indent=2), encoding="utf-8")

    print("=== Phase 5 collect summary ===")
    print(f"period: {start} .. {end}")
    print(f"wrote: {slide_path}")
    for key in (
        "cost",
        "commitments",
        "optimization",
        "trusted_advisor",
        "support",
        "inventory",
        "security",
    ):
        sec = slide[key]
        print(f"  {key:16} {sec['status']:14} {sec.get('reason', '')[:70]}")
    print("coverage rows:")
    for row in slide["coverage"]["data"]["rows"]:
        print(f"  {row['source']:16} {row['status']:14} {row['note'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
