"""End-to-end SBR/QBR pipeline for one job (runs in AgentCore Runtime thread)."""

from __future__ import annotations

import logging
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from agent.pipeline.build.deck_agent import build_deck
from agent.pipeline.collectors.registry import PAYER_KEYS
from agent.pipeline.execution import build_tasks, run_collect
from agent.pipeline.execution.merge import merge_envelopes
from agent.pipeline.normalise.slide_data import build_slide_data_v2
from agent.pipeline.progress import Progress
from agent.pipeline.publish import publish_pptx
from agent.pipeline.session_factory import clear_cache, get_session_for
from config.report_catalog import excluded_sources_for, source_totals_for, sources_for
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
    # Only the sources this report presents are collected, merged and reported.
    report_sources = sources_for(report_type)
    excluded_sources = excluded_sources_for(report_type)
    period = payload["period"]
    start = date.fromisoformat(period["start"][:10])
    end = date.fromisoformat(period["end"][:10])

    mode = int(payload.get("mode") or (1 if management_id else 2))
    mode_reason = payload.get("mode_reason")
    requested_by = str(payload.get("requested_by") or "")
    external_id_param = payload.get("external_id_param")
    external_id_param = str(external_id_param) if external_id_param else None

    progress = Progress(job_id)
    progress.set_running()
    progress.event(
        "info",
        f"Review started (execution_mode={settings.EXECUTION_MODE} "
        f"mode={mode} mode_reason={mode_reason or '-'})",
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
        progress.begin_accounts(len(member_ids))
        # Payer-scoped sources need one unit (the management account) in Mode 1;
        # everything else needs one unit per selected member account.
        progress.begin_sources(
            source_totals_for(
                report_type,
                member_count=len(member_ids),
                has_management=bool(management_id),
            )
        )
        clear_cache()
        # Probe access for members (and management when Mode 1).
        probe_ids = list(member_ids)
        if management_id and management_id not in probe_ids:
            probe_ids.append(management_id)
        for aid in probe_ids:
            sess = get_session_for(
                aid,
                tam_id,
                external_id_param=external_id_param,
                requested_by=requested_by or None,
            )
            sess.client("sts", region_name=settings.AWS_REGION).get_caller_identity()

        # ListAccounts is known only when the management role validated the org
        # (Mode 1). None means "unknown", which classification reports honestly.
        org_account_ids: list[str] | None = None

        # D16: live identity check before collection when Mode 1 is active.
        if mode == 1 and management_id:
            from agent.pipeline.identity import (
                IdentityValidationError,
                validate_management_account,
            )

            mgmt_sess = get_session_for(
                management_id,
                tam_id,
                external_id_param=external_id_param,
                requested_by=requested_by or None,
            )
            try:
                validated = validate_management_account(
                    management_id=management_id,
                    member_ids=member_ids,
                    sts_client=mgmt_sess.client(
                        "sts", region_name=settings.AWS_REGION
                    ),
                    organizations_client=mgmt_sess.client(
                        "organizations", region_name=settings.AWS_REGION
                    ),
                )
                org_account_ids = list(validated.get("org_account_ids") or []) or None
            except IdentityValidationError as exc:
                progress.step("assume_roles").fail(str(exc)[:200])
                raise
        progress.step("assume_roles").done(f"{len(probe_ids)} account(s)")

        tasks = build_tasks(
            member_ids=member_ids,
            management_id=management_id,
            org_account_ids=org_account_ids,
            external_id_param=external_id_param,
            requested_by=requested_by or None,
            excluded_sources=excluded_sources,
        )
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
        # Workers already counted their own accounts live; this is an idempotent
        # safety net (e.g. a worker that died before reporting, threads timeouts).
        for r in results.values():
            if r.kind != "collect_account":
                continue
            try:
                progress.account_done(
                    r.account_id, "failed" if r.status in {"error", "failed"} else r.status
                )
            except Exception:  # noqa: BLE001 — progress must not fail the job
                log.exception("account_done failed for %s", r.account_id)
        # Safety net: a unit that died or timed out never reported its sources; mark
        # them errored (only where nothing was reported) so no progress bar hangs.
        for r in hard_errors:
            unit_key = "payer" if r.kind == "collect_payer" else r.account_id
            keys = (
                PAYER_KEYS
                if r.kind == "collect_payer"
                else tuple(
                    k for k in report_sources if not (management_id and k in PAYER_KEYS)
                )
            )
            for key in keys:
                try:
                    progress.source_done(key, unit_key, "error", overwrite=False)
                except Exception:  # noqa: BLE001 — progress must not fail the job
                    log.warning("source safety net failed source=%s unit=%s", key, unit_key)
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
            sources=report_sources,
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
            sources=report_sources,
        )
        meta = dict(slide_data.get("meta") or {})
        meta["report_type"] = report_type
        if excluded_sources:
            meta["excluded_sources"] = list(excluded_sources)
        meta["mode"] = mode
        if mode_reason:
            meta["mode_reason"] = mode_reason
            meta["scope_note"] = (
                "Cost data collected per account "
                f"({mode_reason.replace('_', ' ')})."
            )
        if requested_by:
            meta["requested_by"] = requested_by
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
