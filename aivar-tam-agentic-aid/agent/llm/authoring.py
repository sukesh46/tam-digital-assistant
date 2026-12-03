"""Deck authoring: spec path (flagged) with repair + deterministic fallback."""

from __future__ import annotations

import json
import logging
from typing import Any

from agent.llm.digest import AccountAliaser, build_digest, collect_account_ids
from decimal import Decimal, InvalidOperation

from agent.llm.fake import minimal_deck_spec_dict
from agent.llm.gateway import HttpLLMGateway, LLMGateway
from agent.llm.guardrails import (
    extract_fact_placeholders,
    validate_footer,
    validate_slide_bullets,
    validate_title,
)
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


# Concrete visual kinds the model may name -> the catalogue's coarse categories.
_VISUAL_CATEGORY = {
    "bar": "chart", "line": "chart", "stacked": "chart", "doughnut": "chart",
    "pie": "chart", "gauge": "chart", "heatmap": "table",
}


def _fact_sections(slide_data: dict[str, Any]) -> dict[str, set[str]]:
    """fact id -> the section(s) of slide_data whose facts list contains it."""
    out: dict[str, set[str]] = {}
    for key, block in slide_data.items():
        if not isinstance(block, dict):
            continue
        for raw in block.get("facts") or []:
            if isinstance(raw, dict) and raw.get("id"):
                out.setdefault(str(raw["id"]), set()).add(key)
    return out


def _sources_of(entry: dict[str, Any] | None) -> list[str]:
    if not entry:
        return []
    return [str(k) for k in (entry.get("required_sources") or []) if k != "meta"]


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
    fact_sections = _fact_sections(slide_data)
    by_title = {str(c.get("title") or ""): c for c in catalogue}

    # The deck must be exactly the planned deck: the model chooses words and
    # visuals, never which slides exist.
    if by_title:
        titles = [s.title for s in spec.slides]
        for planned in by_title:
            if planned not in titles:
                errors.append(f"missing planned slide: {planned}")
        for t in titles:
            if t not in by_title:
                errors.append(f"slide not in plan: {t}")
        for t in {t for t in titles if titles.count(t) > 1}:
            errors.append(f"duplicate slide: {t}")

    section_keys = {k for k, v in slide_data.items() if isinstance(v, dict) and k != "meta"}
    for slide in spec.slides:
        entry = by_title.get(slide.title)
        allowed = set(entry.get("allowed_visuals") or []) if entry else None
        if slide.visual and allowed is not None:
            category = _VISUAL_CATEGORY.get(slide.visual.kind, slide.visual.kind)
            if category not in allowed and slide.type != "insufficient":
                errors.append(
                    f"slide {slide.id}: visual {slide.visual.kind} not in {sorted(allowed)}"
                )
        if (
            allowed is not None
            and slide.type not in allowed
            and slide.type not in {"insufficient", "cover", "closing"}
        ):
            errors.append(f"slide {slide.id}: type {slide.type!r} not in {sorted(allowed)}")
        if slide.visual:
            ref_root = (slide.visual.data_ref or "").split(".", 1)[0]
            if ref_root not in section_keys:
                errors.append(
                    f"slide {slide.id}: visual.data_ref {slide.visual.data_ref!r} "
                    "does not start with a slide_data section"
                )

        # Non-ok sections must be insufficient. The slide's sources come from the
        # catalogue entry (by title); the slide id is only a fallback hint.
        sources = _sources_of(entry)
        if not sources:
            prefix = slide.id.split(".")[0]
            sources = [prefix] if prefix in section_keys else []
        statuses = [
            str((slide_data.get(k) or {}).get("status"))
            for k in sources
            if isinstance(slide_data.get(k), dict)
        ]
        if statuses and "ok" not in statuses and slide.type != "insufficient":
            errors.append(
                f"slide {slide.id}: sources {sources} not ok → must be insufficient"
            )

        errors.extend(
            f"slide {slide.id}: title: {e}"
            for e in validate_title(slide.title, facts=facts, known_fact_ids=known_ids)
        )
        errors.extend(
            f"slide {slide.id}: {e}"
            for e in validate_slide_bullets(
                slide.bullets, facts=facts, known_fact_ids=known_ids
            )
        )
        errors.extend(f"slide {slide.id}: {e}" for e in validate_footer(slide.source_footer))

        cited = [
            pid for b in slide.bullets for pid in extract_fact_placeholders(b)
        ] + list(slide.notes_fact_ids)
        for fid in slide.notes_fact_ids:
            if fid not in known_ids and facts:
                errors.append(f"slide {slide.id}: unknown notes fact {fid}")
        if sources:
            for fid in cited:
                homes = fact_sections.get(fid)
                if homes and not (homes & set(sources)):
                    errors.append(
                        f"slide {slide.id}: fact {fid} is not from this slide's sources "
                        f"{sources}"
                    )
    return errors


# Fact-id prefixes that belong on a slide, so "EKS clusters" cites EKS facts first
# instead of whatever inventory fact comes first.
_FACT_PREFIXES_BY_TITLE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ec2 posture", ("inventory.graviton", "inventory.imds", "inventory.public_ip", "inventory.azs")),
    ("rds and aurora", ("inventory.rds_",)),
    ("elasticache", ("inventory.cache",)),
    ("eks clusters", ("inventory.eks_",)),
    ("network findings", ("inventory.nat", "inventory.idle_eips", "inventory.internet_facing", "inventory.open_admin")),
)


def _facts_for_sources(
    slide_data: dict[str, Any], sources: list[str], limit: int = 3, title: str = ""
) -> list[str]:
    candidates: list[str] = []
    for key in sources:
        block = slide_data.get(key)
        if not isinstance(block, dict) or block.get("status") != "ok":
            continue
        for raw in block.get("facts") or []:
            fid = str(raw.get("id") or "") if isinstance(raw, dict) else ""
            if fid and fid not in candidates:
                candidates.append(fid)
    low = title.lower()
    for needle, prefixes in _FACT_PREFIXES_BY_TITLE:
        if needle in low:
            preferred = [f for f in candidates if f.startswith(prefixes)]
            return preferred[:limit]  # only on-topic facts; none is better than off-topic
    return candidates[:limit]


def fallback_spec_for(
    report_type: str,
    slide_data: dict[str, Any],
) -> DeckSpec:
    """Deterministic spec — never fails the deck. Bullets cite real facts."""
    from agent.pipeline.reports import build_plan_for, slide_catalogue_for

    sections = build_plan_for(report_type, slide_data)
    entries = {c["title"]: c for c in slide_catalogue_for(report_type)}
    slides = []
    for section in sections:
        sources = [k for k in section.data_keys if k != "meta"]
        for planned in section.slides:
            statuses = [
                str((slide_data.get(k) or {}).get("status"))
                for k in sources
                if isinstance(slide_data.get(k), dict)
            ]
            non_ok = [k for k in sources if isinstance(slide_data.get(k), dict)
                      and (slide_data.get(k) or {}).get("status") not in (None, "ok")]
            insufficient = bool(statuses) and "ok" not in statuses
            if planned.form != "text" and non_ok and not insufficient:
                insufficient = False  # some sources ok: render what we have
            stype = "insufficient" if insufficient and planned.form != "text" else planned.form
            if planned.title.lower().startswith("section:") or planned.title in {
                "Cover", "Agenda", "Thank you", "How to read this deck",
            }:
                stype = "text"
            if stype == "insufficient":
                reason = next(
                    (str((slide_data.get(k) or {}).get("reason") or "") for k in non_ok
                     if (slide_data.get(k) or {}).get("reason")),
                    "Data for this section was not available.",
                )
                bullets = [reason[:90]]
            else:
                ids = _facts_for_sources(slide_data, sources, title=planned.title)
                bullets = ["{{fact:%s}}" % fid for fid in ids] or [
                    "No computed facts for this section."
                ]
            cat = entries.get(planned.title) or {}
            allowed = list(cat.get("allowed_visuals") or [])
            if allowed and stype not in allowed and stype not in {"insufficient", "text"}:
                stype = allowed[0]  # the plan's form must be one the catalogue allows
            entry: dict[str, Any] = {
                "id": str(cat.get("id") or f"{section.key}.{planned.title[:20]}"),
                "type": stype,
                "title": planned.title[:58],
                "bullets": bullets[:4],
                "source_footer": "Collected sources",
                "notes_fact_ids": [],
            }
            slides.append(entry)
    meta = slide_data.get("meta") or {}
    raw = {
        "report_type": report_type if report_type in {"sbr", "qbr"} else "sbr",
        "meta": {
            "customer": str(meta.get("customer") or ""),
            "period_label": str(meta.get("period_label") or ""),
        },
        "slides": slides or minimal_deck_spec_dict(report_type=report_type)["slides"],
    }
    return DeckSpec.model_validate(raw)


def _finalise(spec: DeckSpec, *, aliaser: AccountAliaser, plan_titles: list[str]) -> DeckSpec:
    """Plan order + real account ids in bullets/footers (never in titles)."""
    order = {t: i for i, t in enumerate(plan_titles)}
    data = spec.model_dump()
    data["slides"] = sorted(
        data["slides"], key=lambda s: order.get(s["title"], len(order))
    )
    for slide in data["slides"]:
        slide["bullets"] = [aliaser.restore(b) for b in slide["bullets"]]
        slide["source_footer"] = aliaser.restore(slide.get("source_footer") or "")
    return DeckSpec.model_validate(data)


def author_deck_spec(
    slide_data: dict[str, Any],
    *,
    report_type: str = "sbr",
    gateway: LLMGateway | None = None,
    job_id: str | None = None,
) -> DeckSpec:
    """Spec path: model JSON → validate → one repair → fallback spec."""
    settings = load_settings()
    catalogue = list(slide_catalogue_for(report_type))
    plan_titles = [str(c.get("title") or "") for c in catalogue]
    allowed_by_title = {
        str(c.get("title") or ""): list(c.get("allowed_visuals") or []) for c in catalogue
    }
    try:
        ids = collect_account_ids(
            slide_data, list((slide_data.get("meta") or {}).get("accounts") or [])
        )
        aliaser = AccountAliaser(ids)
        digest = build_digest(
            slide_data,
            max_chars=settings.LLM_DIGEST_MAX_CHARS,
            account_ids=ids,
            aliaser=aliaser,
        )
    except Exception as exc:  # noqa: BLE001 — never let digest problems fail the deck
        log.warning("digest build failed (%s); using deterministic spec", type(exc).__name__)
        return fallback_spec_for(report_type, slide_data)

    schema = json.dumps(DeckSpec.model_json_schema())
    from agent.pipeline.reports import build_plan_for

    plan = build_plan_for(report_type, slide_data)
    planned = [
        {
            "section": s.key,
            "title": p.title,
            "allowed_visuals": allowed_by_title.get(p.title, ["text"]),
            "form": p.form,
        }
        for s in plan
        for p in s.slides
    ]
    system = render_spec_system(
        schema_json=schema,
        catalogue_json=json.dumps(catalogue),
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
    previous = ""
    for role in (ModelRole.AUTHOR, *REPAIR_ROUTE):
        try:
            if not errors:
                prompt = user
            else:
                # The repair model must see what it is repairing, not just the errors.
                prompt = (
                    user
                    + "\n\nYour previous JSON:\n"
                    + previous[:20000]
                    + "\n\nFix ONLY these validation errors; return the full corrected JSON:\n"
                    + json.dumps(errors[:30])
                )
            raw = gw.complete_json(role=role, system=system, user=prompt, job_id=job_id)
            previous = json.dumps(raw if not isinstance(raw, DeckSpec) else raw.model_dump(), default=str)
            spec = raw if isinstance(raw, DeckSpec) else DeckSpec.model_validate(raw)
            errors = _validate_spec(spec, slide_data=slide_data, catalogue=catalogue)
            if not errors:
                return _finalise(spec, aliaser=aliaser, plan_titles=plan_titles)
        except Exception as exc:  # noqa: BLE001
            errors = [str(exc)[:400]]
            log.warning("spec authoring role=%s failed: %s", role.value, type(exc).__name__)
            continue
    log.warning("spec authoring falling back to deterministic spec errors=%s", errors[:5])
    return fallback_spec_for(report_type, slide_data)
