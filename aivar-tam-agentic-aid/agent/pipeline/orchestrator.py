"""End-to-end SBR/QBR pipeline for one job (runs in AgentCore Runtime thread)."""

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
    report_type = str(payload.get("report_type") or "sbr")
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
        if len(member_ids) > settings.MAX_ACCOUNTS_PER_JOB:
            raise ValueError(
                f"too many accounts: {len(member_ids)} exceeds "
                f"MAX_ACCOUNTS_PER_JOB={settings.MAX_ACCOUNTS_PER_JOB}"
            )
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
        hard_errors = [
            r for r in results.values() if r.status in {"error", "failed", "timed_out"}
        ]
        partials = [r for r in results.values() if r.status == "partial"]
        for r in results.values():
            try:
                progress.account_done(r.account_id, r.status)
            except Exception:  # noqa: BLE001 — progress must not fail the job
                log.exception("account_done failed for %s", r.account_id)
        detail = (
            f"ok={len(results) - len(hard_errors) - len(partials)} "
            f"partial={len(partials)} failed={len(hard_errors)}/{len(results)}"
        )
        if hard_errors and not any(r.status in {"ok", "partial"} for r in results.values()):
            progress.step("collect_cost").fail(detail)
        elif hard_errors or partials:
            progress.step("collect_cost").warn(detail)
        else:
            progress.step("collect_cost").done(detail)
        # Remaining collect UI steps reflect that units already finished.
        for step_key in ("collect_opt_ta", "collect_support", "collect_inv_sec"):
            progress.step(step_key).start()
            if hard_errors and not any(
                r.status in {"ok", "partial"} for r in results.values()
            ):
                progress.step(step_key).fail("collect units failed")
            elif hard_errors or partials:
                progress.step(step_key).warn("included in collect units")
            else:
                progress.step(step_key).done("included in collect units")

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
        meta = dict(slide_data.get("meta") or {})
        meta["report_type"] = report_type
        slide_data["meta"] = meta
        progress.step("normalise").done("slide_data ready")

        progress.step("build").start("Code Interpreter")
        prefer_fallback = settings.DECK_PREFER_FALLBACK == "1"
        # Canonical tables are for audit/facts; strip before Code Interpreter upload.
        slide_data.pop("_canonical", None)
        with tempfile.TemporaryDirectory() as tmp:
            out_name = "sbr.pptx" if report_type == "sbr" else "qbr.pptx"
            out_pptx = Path(tmp) / out_name
            build_result = build_deck(
                slide_data,
                out_pptx=out_pptx,
                profile=None,
                prefer_fallback=prefer_fallback,
                report_type=report_type,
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
                report_type=report_type,
            )
            result["execution_mode"] = settings.EXECUTION_MODE
            progress.step("publish").done(result["s3_key"].rsplit("/", 1)[-1])
            progress.succeed(result)
            progress.event("info", "Review completed")
    except Exception:  # noqa: BLE001
        log.exception("pipeline failed job_id=%s", job_id)
        progress.fail("Review failed; please retry")
        progress.event("error", "pipeline failed")
