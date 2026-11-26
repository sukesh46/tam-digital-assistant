"""End-to-end QBR pipeline for one job (runs in AgentCore Runtime thread)."""

from __future__ import annotations

import logging
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from agent.pipeline.build.deck_agent import build_deck
from agent.pipeline.collectors.commitments import collect_commitments
from agent.pipeline.collectors.cost_explorer import collect_cost
from agent.pipeline.collectors.cost_opt_hub import collect_optimization
from agent.pipeline.collectors.iam_security import collect_security
from agent.pipeline.collectors.inventory import collect_inventory
from agent.pipeline.collectors.support_cases import collect_support
from agent.pipeline.collectors.trusted_advisor import collect_trusted_advisor
from agent.pipeline.normalise.build_slide_data import build_slide_data
from agent.pipeline.progress import Progress
from agent.pipeline.publish import publish_pptx
from agent.pipeline.session_factory import clear_cache, get_session_for
from config.settings import load_settings

log = logging.getLogger(__name__)


def _to_dict(result) -> dict[str, Any]:
    return {
        "status": result.status,
        "reason": result.reason,
        "how_to_enable": result.how_to_enable,
        "data": result.data,
        "per_account": result.per_account,
    }


def run(payload: dict[str, Any]) -> None:
    settings = load_settings()
    job_id = str(payload["job_id"])
    tam_id = str(payload["tam_id"])
    account_ids = [str(a) for a in payload["account_ids"]]
    customer_name = str(payload["customer_name"])
    period = payload["period"]
    start = date.fromisoformat(period["start"][:10])
    end = date.fromisoformat(period["end"][:10])

    progress = Progress(job_id)
    progress.set_running()
    progress.event("info", "Review started")

    try:
        if len(account_ids) > 20:
            raise ValueError("too many accounts")

        progress.step("assume_roles").start()
        clear_cache()
        sessions = {}
        for aid in account_ids:
            sessions[aid] = get_session_for(aid, tam_id)
            sessions[aid].client("sts", region_name=settings.AWS_REGION).get_caller_identity()
        progress.step("assume_roles").done(f"{len(account_ids)} account(s)")
        payer = sessions[account_ids[0]]

        def ce():
            return payer.client("ce", region_name=settings.CE_REGION)

        def sp():
            return payer.client("savingsplans", region_name=settings.CE_REGION)

        def coh():
            return payer.client("cost-optimization-hub", region_name=settings.COH_REGION)

        def support(aid: str):
            return sessions[aid].client("support", region_name=settings.SUPPORT_REGION)

        def ta(aid: str):
            return sessions[aid].client(
                "trustedadvisor", region_name=settings.TRUSTED_ADVISOR_REGION
            )

        def iam(aid: str):
            return sessions[aid].client("iam", region_name=settings.AWS_REGION)

        progress.step("collect_cost").start()
        cost = collect_cost(
            client_factory=ce, account_ids=account_ids, start=start, end=end
        )
        commitments = collect_commitments(
            ce_client_factory=ce, sp_client_factory=sp, start=start, end=end
        )
        progress.step("collect_cost").done(
            f"cost={cost.status} commitments={commitments.status}"
        )
        if cost.data and cost.data.get("ce_calls"):
            progress.event("info", f"Cost Explorer calls: {cost.data['ce_calls']}")

        progress.step("collect_opt_ta").start()
        optimization = collect_optimization(client_factory=coh)
        trusted = collect_trusted_advisor(
            ta_client_factory=ta,
            support_client_factory=support,
            account_ids=account_ids,
        )
        progress.step("collect_opt_ta").done(
            f"opt={optimization.status} ta={trusted.status}"
        )

        progress.step("collect_support").start()
        support_res = collect_support(
            client_factory=support,
            account_ids=account_ids,
            after=datetime(start.year, start.month, start.day, tzinfo=timezone.utc),
        )
        progress.step("collect_support").done(support_res.status)

        progress.step("collect_inv_sec").start()
        inventory = collect_inventory(
            session_factory=lambda aid: get_session_for(aid, tam_id),
            account_ids=account_ids,
            home_region=settings.AWS_REGION,
        )
        security = collect_security(client_factory=iam, account_ids=account_ids)
        progress.step("collect_inv_sec").done(
            f"inventory={inventory.status} security={security.status}"
        )

        raw = {
            "cost": _to_dict(cost),
            "commitments": _to_dict(commitments),
            "optimization": _to_dict(optimization),
            "trusted_advisor": _to_dict(trusted),
            "support": _to_dict(support_res),
            "inventory": _to_dict(inventory),
            "security": _to_dict(security),
        }
        sources = {k: {"status": v["status"], "reason": v.get("reason", "")} for k, v in raw.items()}
        progress.set_sources(sources)

        progress.step("normalise").start()
        slide_data = build_slide_data(
            raw,
            customer_name=customer_name,
            account_ids=account_ids,
            period_start=start.isoformat(),
            period_end=end.isoformat(),
        )
        progress.step("normalise").done("slide_data ready")

        progress.step("build").start("Code Interpreter")
        prefer_fallback = settings.DECK_PREFER_FALLBACK == "1"
        with tempfile.TemporaryDirectory() as tmp:
            out_pptx = Path(tmp) / "qbr.pptx"
            build_result = build_deck(
                slide_data,
                out_pptx=out_pptx,
                profile=None,
                prefer_fallback=prefer_fallback,
            )
            progress.step("build").done(
                f"slides={build_result['slide_count']} mode={build_result['build_mode']}"
            )

            progress.step("publish").start()
            result = publish_pptx(
                job_id=job_id,
                local_path=out_pptx,
                customer_name=customer_name,
                period_label=slide_data["meta"]["period_label"],
                slide_count=int(build_result["slide_count"]),
                insufficient_sections=list(build_result["insufficient_sections"]),
                build_mode=str(build_result["build_mode"]),
                slide_data=slide_data,
            )
            progress.step("publish").done(result["s3_key"].rsplit("/", 1)[-1])
            progress.succeed(result)
            progress.event("info", "Review completed")
    except Exception as exc:  # noqa: BLE001
        log.exception("pipeline failed job_id=%s", job_id)
        progress.fail("Review failed; please retry")
        progress.event("error", "pipeline failed")
