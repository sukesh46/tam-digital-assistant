"""End-to-end QBR pipeline for one job (runs in AgentCore Runtime thread)."""

from __future__ import annotations

import logging
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from agent.pipeline.build.deck_agent import build_deck
from agent.pipeline.execution import build_tasks, run_collect
from agent.pipeline.execution.merge import merge_envelopes
from agent.pipeline.normalise.slide_data import build_slide_data_v2
from agent.pipeline.progress import Progress
from agent.pipeline.publish import publish_pptx
from agent.pipeline.session_factory import clear_cache, get_session_for
from config.settings import load_settings

log = logging.getLogger(__name__)


def run(payload: dict[str, Any]) -> None:
    settings = load_settings()
    job_id = str(payload["job_id"])
    tam_id = str(payload["tam_id"])
    # Prefer explicit member list; fall back to legacy account_ids.
    member_ids = [
        str(a)
        for a in (
            payload.get("member_account_ids")
            or payload.get("account_ids")
            or []
        )
    ]
    management_id = payload.get("management_id")
    management_id = str(management_id) if management_id else None
    customer_name = str(payload["customer_name"])
    period = payload["period"]
    start = date.fromisoformat(period["start"][:10])
    end = date.fromisoformat(period["end"][:10])

    progress = Progress(job_id)
    progress.set_running()
    progress.event(
        "info",
        f"Review started (execution_mode={settings.EXECUTION_MODE})",
    )

    try:
        if len(member_ids) > settings.MAX_ACCOUNTS:
            raise ValueError("too many accounts")
        if not member_ids:
            raise ValueError("at least one member account is required")

        progress.step("assume_roles").start()
        clear_cache()
        # Probe access for members (and management when Mode 1).
        probe_ids = list(member_ids)
        if management_id and management_id not in probe_ids:
            probe_ids.append(management_id)
        for aid in probe_ids:
            sess = get_session_for(aid, tam_id)
            sess.client("sts", region_name=settings.AWS_REGION).get_caller_identity()
        progress.step("assume_roles").done(f"{len(probe_ids)} account(s)")

        tasks = build_tasks(member_ids=member_ids, management_id=management_id)
        progress.step("collect_cost").start(
            f"{settings.EXECUTION_MODE}: {len(tasks)} task(s)"
        )
        results = run_collect(
            tasks,
            job_id=job_id,
            tam_id=tam_id,
            start=start,
            end=end,
            period={"start": period["start"], "end": period["end"]},
        )
        errors = [r for r in results.values() if r.status != "ok"]
        progress.step("collect_cost").done(
            f"tasks_ok={len(results) - len(errors)}/{len(results)}"
        )
        # Remaining collect UI steps are informational once units finished.
        progress.step("collect_opt_ta").start()
        progress.step("collect_opt_ta").done("included in collect units")
        progress.step("collect_support").start()
        progress.step("collect_support").done("included in collect units")
        progress.step("collect_inv_sec").start()
        progress.step("collect_inv_sec").done("included in collect units")

        raw = merge_envelopes(
            job_id=job_id,
            member_ids=member_ids,
            management_id=management_id,
        )
        sources = {
            k: {"status": v.get("status", "error"), "reason": v.get("reason", "")}
            for k, v in raw.items()
        }
        progress.set_sources(sources)

        progress.step("normalise").start()
        slide_data = build_slide_data_v2(
            raw,
            customer_name=customer_name,
            account_ids=member_ids,
            period_start=start.isoformat(),
            period_end=end.isoformat(),
        )
        progress.step("normalise").done("slide_data ready")

        progress.step("build").start("Code Interpreter")
        prefer_fallback = settings.DECK_PREFER_FALLBACK == "1"
        # Canonical tables are for audit/facts; strip before Code Interpreter upload.
        slide_data.pop("_canonical", None)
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
            result["execution_mode"] = settings.EXECUTION_MODE
            progress.step("publish").done(result["s3_key"].rsplit("/", 1)[-1])
            progress.succeed(result)
            progress.event("info", "Review completed")
    except Exception:  # noqa: BLE001
        log.exception("pipeline failed job_id=%s", job_id)
        progress.fail("Review failed; please retry")
        progress.event("error", "pipeline failed")
