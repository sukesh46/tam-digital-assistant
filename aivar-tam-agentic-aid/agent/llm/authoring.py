"""Deck authoring: spec path (flagged) with repair + deterministic fallback."""

from __future__ import annotations

import json
import logging
from typing import Any

from agent.llm.digest import AccountAliaser, build_digest
from decimal import Decimal, InvalidOperation

from agent.llm.fake import minimal_deck_spec_dict
from agent.llm.gateway import HttpLLMGateway, LLMGateway
from agent.llm.guardrails import validate_slide_bullets
from agent.llm.models import ModelRole, REPAIR_ROUTE
from agent.llm.prompts import render_spec_system, render_spec_user
from agent.llm.schemas import DeckSpec
from agent.pipeline.normalise.facts import Fact
from agent.pipeline.reports import get_report, slide_catalogue_for
from config.settings import load_settings

log = logging.getLogger(__name__)


def _facts_from_slide_data(slide_data: dict[str, Any]) -> list[Fact]:
    out: list[Fact] = []
    for key, block in slide_data.items():
        if not isinstance(block, dict):
            continue
        for raw in block.get("facts") or []:
            if not isinstance(raw, dict):
                continue
            try:
                value = raw.get("value")
                dec: Decimal | None
                if value in (None, ""):
                    dec = None
                else:
                    try:
                        dec = Decimal(str(value))
                    except (InvalidOperation, ValueError):
                        dec = None
                out.append(
                    Fact(
                        id=str(raw.get("id") or ""),
                        text=str(raw.get("text") or ""),
                        value=dec,
                        unit=str(raw.get("unit") or ""),
                        direction=raw.get("direction") or "none",  # type: ignore[arg-type]
                        source=str(raw.get("source") or key),
                        severity=raw.get("severity") or "info",  # type: ignore[arg-type]
                        accounts=tuple(raw.get("accounts") or ()),
                    )
                )
            except Exception:  # noqa: BLE001
                continue
    return out


def _validate_spec(
    spec: DeckSpec,
    *,
    slide_data: dict[str, Any],
    catalogue: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    if not spec.slides:
        errors.append("deck has no slides")
        return errors
    facts = _facts_from_slide_data(slide_data)
    known_ids = {f.id for f in facts}
    allowed_by_title = {
        str(c.get("title") or ""): set(c.get("allowed_visuals") or [])
        for c in catalogue
    }
    for slide in spec.slides:
        # Catalogue: if title matches a planned slide, visual must be allowed.
        allowed = allowed_by_title.get(slide.title)
        if slide.visual and allowed is not None and slide.visual.kind not in allowed:
            if "text" not in allowed and slide.type != "insufficient":
                errors.append(
                    f"slide {slide.id}: visual {slide.visual.kind} not in {sorted(allowed)}"
                )
        # Insufficient rule
        section_key = slide.id.split(".")[0] if "." in slide.id else None
        status = None
        if section_key and isinstance(slide_data.get(section_key), dict):
            status = slide_data[section_key].get("status")
        if status and status != "ok" and slide.type != "insufficient":
            errors.append(f"slide {slide.id}: section {section_key} not ok → must be insufficient")
        errs = validate_slide_bullets(
            slide.bullets,
            facts=facts,
            known_fact_ids=known_ids,
        )
        errors.extend(f"slide {slide.id}: {e}" for e in errs)
        for fid in slide.notes_fact_ids:
            if fid not in known_ids and facts:
                errors.append(f"slide {slide.id}: unknown notes fact {fid}")
    return errors


def fallback_spec_for(
    report_type: str,
    slide_data: dict[str, Any],
) -> DeckSpec:
    """Deterministic spec with generic titles — never fails the deck."""
    report = get_report(report_type)
    plan = report.plan_builder_name
    from agent.pipeline.reports import build_plan_for

    sections = build_plan_for(report_type, slide_data)
    slides = []
    for section in sections:
        for planned in section.slides:
            status = "ok"
            for key in section.data_keys:
                block = slide_data.get(key)
                if isinstance(block, dict) and block.get("status") not in (None, "ok"):
                    if key != "meta":
                        status = str(block.get("status"))
                        break
            stype = "insufficient" if status != "ok" and planned.form != "text" else (
                "kpi" if planned.form == "kpi" else planned.form
            )
            if planned.title.lower().startswith("section:") or planned.title in {
                "Cover",
                "Agenda",
                "Thank you",
                "How to read this deck",
            }:
                stype = "text"
            slides.append(
                {
                    "id": f"{section.key}.{planned.title[:20]}",
                    "type": stype if stype != "chart" else "chart",
                    "title": planned.title[:58],
                    "bullets": (
                        ["Data for this section was not available."]
                        if stype == "insufficient"
                        else ["Summary prepared from collected facts."]
                    ),
                    "source_footer": "Collected sources",
                    "notes_fact_ids": [],
                }
            )
    meta = slide_data.get("meta") or {}
    raw = {
        "report_type": report_type if report_type in {"sbr", "qbr"} else "sbr",
        "meta": {
            "customer": str(meta.get("customer") or ""),
            "period_label": str(meta.get("period_label") or ""),
        },
        "slides": slides or minimal_deck_spec_dict(report_type=report_type)["slides"],
    }
    _ = plan
    return DeckSpec.model_validate(raw)


def author_deck_spec(
    slide_data: dict[str, Any],
    *,
    report_type: str = "sbr",
    gateway: LLMGateway | None = None,
    job_id: str | None = None,
) -> DeckSpec:
    """Spec path: model JSON → validate → one repair → fallback spec."""
    settings = load_settings()
    cfg_max = settings.LLM_DIGEST_MAX_CHARS
    digest = build_digest(
        slide_data,
        max_chars=cfg_max,
        account_ids=list((slide_data.get("meta") or {}).get("accounts") or []),
    )
    catalogue = list(slide_catalogue_for(report_type))
    schema = json.dumps(DeckSpec.model_json_schema())
    from agent.pipeline.reports import build_plan_for

    plan = build_plan_for(report_type, slide_data)
    planned = [
        {
            "section": s.key,
            "title": p.title,
            "allowed_visuals": ["chart", "table", "kpi", "text"],
            "form": p.form,
        }
        for s in plan
        for p in s.slides
    ]
    system = render_spec_system(
        schema_json=schema,
        catalogue_json=json.dumps(catalogue[:40]),
        prompt_version=settings.LLM_PROMPT_VERSION,
    )
    user = render_spec_user(
        digest_json=json.dumps(digest, default=str),
        customer=str((slide_data.get("meta") or {}).get("customer") or ""),
        period=str((slide_data.get("meta") or {}).get("period_label") or ""),
        planned_slides_json=json.dumps(planned),
    )

    gw: LLMGateway = gateway or HttpLLMGateway()
    errors: list[str] = []
    for role in (ModelRole.AUTHOR, *REPAIR_ROUTE):
        try:
            if role is ModelRole.AUTHOR and not errors:
                raw = gw.complete_json(
                    role=role, system=system, user=user, job_id=job_id
                )
            else:
                repair_user = (
                    user
                    + "\n\nFix ONLY these validation errors; return full JSON:\n"
                    + json.dumps(errors)
                )
                raw = gw.complete_json(
                    role=role, system=system, user=repair_user, job_id=job_id
                )
            if isinstance(raw, DeckSpec):
                spec = raw
            else:
                spec = DeckSpec.model_validate(raw)
            errors = _validate_spec(spec, slide_data=slide_data, catalogue=catalogue)
            if not errors:
                return spec
        except Exception as exc:  # noqa: BLE001
            errors = [str(exc)[:200]]
            log.warning("spec authoring role=%s failed: %s", role.value, exc)
            continue
    log.warning("spec authoring falling back to deterministic spec errors=%s", errors[:5])
    return fallback_spec_for(report_type, slide_data)
