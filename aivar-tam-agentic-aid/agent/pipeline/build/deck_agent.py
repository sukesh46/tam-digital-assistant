"""Build an SBR/QBR deck via Code Interpreter (+ optional model snippets/spec)."""

from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Literal

from agent.llm.client import generate_fenced_python
from agent.llm.prompts import fenced_instruction, system_prompt, user_prompt_for_section
from agent.pipeline.build.fallback import expected_slides_for, fallback_snippet
from agent.pipeline.build.interpreter import (
    SPEC_PATH_UPLOAD_NAMES,
    InterpreterSession,
    upload_build_inputs,
)
from agent.pipeline.build.plan import plan_as_prompt_lines
from agent.pipeline.reports import build_plan_for, get_report
from config.settings import load_settings

log = logging.getLogger(__name__)

BuildMode = Literal["model", "fallback", "mixed", "spec"]

ROOT = Path(__file__).resolve().parents[3]
# Deprecated alias: prefer report registry skill_dir (Phase 5).
SKILL_ROOT = ROOT / "skills" / "sbr-deck-builder"
RENDER_SPEC = ROOT / "skills" / "_shared" / "scripts" / "render_spec.py"


def _load_inline_skill(skill_dir: Path) -> str:
    shared = skill_dir.parent / "_shared" / "references"
    parts = [
        (skill_dir / "SKILL.md").read_text(encoding="utf-8"),
        (skill_dir / "references" / "deck-structure.md").read_text(encoding="utf-8"),
        (skill_dir / "references" / "python-pptx-rules.md").read_text(encoding="utf-8"),
        (shared / "insufficient-data.md").read_text(encoding="utf-8"),
        (shared / "facts-and-insights.md").read_text(encoding="utf-8"),
        (skill_dir / "references" / "visual-selection.md").read_text(encoding="utf-8"),
    ]
    # Trim data-contract — keep first ~120 lines
    dc = (shared / "data-contract.md").read_text(encoding="utf-8")
    parts.append("\n".join(dc.splitlines()[:120]))
    return "\n\n".join(parts)


def _extract_fenced_python(text: str) -> str | None:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if not m:
        return None
    return m.group(1).strip()


def _sanitize_model_snippet(snippet: str) -> str:
    """Drop lifecycle calls that would wipe or finalize the deck mid-run."""
    cleaned: list[str] = []
    for line in snippet.splitlines():
        if re.search(r"\b(start_deck|save_deck)\s*\(", line):
            continue
        if re.search(r"^\s*from\s+build_helpers\s+import", line):
            continue
        if re.search(r"^\s*import\s+pptx|^\s*from\s+pptx", line):
            raise RuntimeError("model used forbidden pptx import")
        cleaned.append(line)
    body = "\n".join(cleaned).strip()
    if not body:
        raise RuntimeError("model snippet empty after sanitize")
    if "cats=" in body:
        raise RuntimeError("model used invalid keyword cats=")
    return body


def _ask_model_fenced(
    *,
    profile: str | None,
    system: str,
    user: str,
) -> str:
    """Ask the AI gateway for a fenced-python reply."""
    return generate_fenced_python(
        profile=profile,
        system=system,
        user=user + "\n\n" + fenced_instruction(),
    )


def _section_json(slide_data: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: slide_data.get(k) for k in keys}


def parse_slide_count(out: str) -> int:
    """Parse interpreter stdout/event JSON for a slide_count print."""
    m = re.search(r"SLIDE_COUNT['\"]?\s*[:=]?\s*(\d+)", out)
    if not m:
        m = re.search(r"SLIDE_COUNT(?:\\n|\s)+(\d+)", out)
    if not m:
        raise RuntimeError(f"could not parse slide_count from {out[:400]}")
    return int(m.group(1))


def _slide_count(session: InterpreterSession) -> int:
    # Print on one line; still accept a newline between label and value
    # (some CI runtimes pretty-print stdout).
    out = session.execute(
        "from build_helpers import slide_count\n"
        "print('SLIDE_COUNT=' + str(slide_count()))\n"
    )
    return parse_slide_count(out)


def _insufficient_sections(slide_data: dict[str, Any]) -> list[str]:
    """Sources whose section is not ok (publish and the UI report these)."""
    from agent.pipeline.collectors.registry import SOURCE_KEYS

    excluded = set((slide_data.get("meta") or {}).get("excluded_sources") or [])
    return [
        k
        for k in SOURCE_KEYS
        if k not in excluded and (slide_data.get(k) or {}).get("status") != "ok"
    ]


def _build_deck_spec_path(
    slide_data: dict[str, Any],
    *,
    out_pptx: Path,
    profile: str | None,
    report_type: str | None,
    gateway: Any | None = None,
) -> dict[str, Any]:
    """Author a DeckSpec, upload fixed renderer inputs, run render_spec.py."""
    from agent.llm.authoring import author_deck_spec
    from agent.llm.gateway import HttpLLMGateway

    report = get_report(report_type)
    template = report.template_path
    helpers = report.shared_dir / "scripts" / "build_helpers.py"
    gw = gateway or HttpLLMGateway(profile=profile)
    spec = author_deck_spec(
        slide_data, report_type=report.id, gateway=gw
    )
    spec_dict = spec.model_dump()
    out_name = out_pptx.name or f"{report.filename_stem.lower()}.pptx"

    session = InterpreterSession(profile=profile)
    session.start(timeout_seconds=1800)
    try:
        upload_build_inputs(
            session,
            template_path=template,
            helpers_path=helpers,
            slide_data=slide_data,
            deck_spec=spec_dict,
            render_spec_path=RENDER_SPEC,
        )
        # Harness contract: fixed renderer command, no model-authored code.
        out = session.execute(
            "import importlib.util\n"
            "spec = importlib.util.spec_from_file_location('render_spec', 'render_spec.py')\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            f"rc = mod.main(['deck_spec.json','data/slide_data.json',"
            f"'template.pptx',{out_name!r}])\n"
            "print('RENDER_RC=' + str(rc))\n"
        )
        final_count = parse_slide_count(out)
        pptx_bytes = session.get_binary(out_name)
        out_pptx.parent.mkdir(parents=True, exist_ok=True)
        out_pptx.write_bytes(pptx_bytes)
        return {
            "build_mode": "spec",
            "slide_count": final_count,
            "bytes": len(pptx_bytes),
            "path": str(out_pptx),
            "authoring_mode": "spec",
            "insufficient_sections": _insufficient_sections(slide_data),
            "spec_slide_count": len(spec.slides),
            "upload_names": list(SPEC_PATH_UPLOAD_NAMES),
            "used_model_sections": 1,
            "used_fallback_sections": 0,
        }
    finally:
        session.stop()


def build_deck(
    slide_data: dict[str, Any],
    *,
    out_pptx: Path,
    profile: str | None = None,
    prefer_fallback: bool | None = None,
    max_model_retries: int = 2,
    report_type: str | None = None,
    gateway: Any | None = None,
) -> dict[str, Any]:
    """
    Upload inputs to Code Interpreter, build section-by-section, download pptx.

    Returns result metadata including build_mode and slide_count.
    """
    settings = load_settings()
    if prefer_fallback is None:
        prefer_fallback = settings.DECK_PREFER_FALLBACK == "1"
    if settings.DECK_AUTHORING_MODE == "spec":
        return _build_deck_spec_path(
            slide_data,
            out_pptx=out_pptx,
            profile=profile,
            report_type=report_type,
            gateway=gateway,
        )
    report = get_report(report_type)
    template = report.template_path
    helpers = report.shared_dir / "scripts" / "build_helpers.py"
    skill_text = (
        _load_inline_skill(report.skill_dir) if settings.SKILL_MODE == "inline" else ""
    )
    sys_p = system_prompt(skill_text=skill_text)
    plan = build_plan_for(report.id, slide_data)

    session = InterpreterSession(profile=profile)
    # Model use is bounded: a wall-clock budget, and a breaker that stops asking the
    # gateway after two sections in a row failed every attempt (bad key, bad alias,
    # outage). Everything after that is the deterministic fallback.
    model_deadline = time.monotonic() + settings.LLM_BUILD_BUDGET_SECONDS
    failed_sections_in_a_row = 0
    used_fallback = 0
    used_model = 0
    session.start(timeout_seconds=1800)
    try:
        upload_build_inputs(
            session,
            template_path=template,
            helpers_path=helpers,
            slide_data=slide_data,
        )
        session.execute(
            "from build_helpers import *\nprint(start_deck())\n",
            clear_context=True,
        )

        meta = slide_data.get("meta") or {}
        customer = str(meta.get("customer") or "Customer")
        period = str(meta.get("period_label") or "")

        for section in plan:
            before = _slide_count(session)
            snippet: str | None = None
            source: str = "fallback"
            slide_lines = plan_as_prompt_lines(section)
            forms = [s.form for s in section.slides]

            model_allowed = (
                not prefer_fallback
                and settings.CODE_PROTOCOL in {"tool", "fenced"}
                and failed_sections_in_a_row < 2
                and time.monotonic() < model_deadline
            )
            if model_allowed:
                # Fenced path: one gateway call per section.
                for attempt in range(max_model_retries):
                    if time.monotonic() >= model_deadline:
                        log.warning("model budget spent; using fallback section=%s", section.key)
                        break
                    try:
                        user = user_prompt_for_section(
                            name=section.key,
                            slides=slide_lines,
                            section_json=_section_json(slide_data, section.data_keys),
                            customer_name=customer,
                            period_label=period,
                            forms=forms,
                        )
                        text = _ask_model_fenced(profile=profile, system=sys_p, user=user)
                        raw_snip = _extract_fenced_python(text)
                        if not raw_snip:
                            raise RuntimeError("no fenced python in model reply")
                        snippet = _sanitize_model_snippet(raw_snip)
                        out = session.execute(snippet)
                        if "Traceback" in out:
                            raise RuntimeError(out[:800])
                        after_try = _slide_count(session)
                        if after_try < before:
                            raise RuntimeError(
                                f"slide count dropped {before}->{after_try} (likely wiped)"
                            )
                        if after_try == before:
                            raise RuntimeError("model produced no new slides")
                        source = "model"
                        used_model += 1
                        break
                    except Exception as exc:  # noqa: BLE001
                        log.warning(
                            "model section=%s attempt=%s failed: %s",
                            section.key,
                            attempt + 1,
                            exc,
                        )
                        snippet = None
                        try:
                            cur = _slide_count(session)
                        except Exception:  # noqa: BLE001
                            cur = 0
                        if cur < before:
                            log.warning("recovering deck via full fallback rebuild")
                            session.execute(
                                "from build_helpers import *\nprint(start_deck())\n",
                                clear_context=True,
                            )
                            for prior in plan:
                                if prior.key == section.key:
                                    break
                                session.execute(
                                    fallback_snippet(
                                        prior.key, slide_data, report_type=report.id
                                    )
                                )
                                used_fallback += 1
                            before = _slide_count(session)
                if snippet is None:
                    source = "fallback"
                    failed_sections_in_a_row += 1
                else:
                    failed_sections_in_a_row = 0

            if source == "fallback":
                snippet = fallback_snippet(
                    section.key, slide_data, report_type=report.id
                )
                out = session.execute(snippet)
                if "Traceback" in out:
                    log.error("fallback failed section=%s out=%s", section.key, out[:800])
                    raise RuntimeError(f"fallback failed for {section.key}")
                used_fallback += 1

            after = _slide_count(session)
            expected = expected_slides_for(section.key, slide_data)
            gained = after - before
            log.info(
                "section=%s source=%s forms=%s slides %+d (expected~%s) total=%s",
                section.key,
                source,
                forms,
                gained,
                expected,
                after,
            )
            if gained < 1:
                session.execute(
                    fallback_snippet(section.key, slide_data, report_type=report.id)
                )
                used_fallback += 1

        final_count = _slide_count(session)
        if final_count < 10:
            log.warning("final slide_count=%s too low; rebuilding with fallback only", final_count)
            session.execute(
                "from build_helpers import *\nprint(start_deck())\n",
                clear_context=True,
            )
            used_model = 0
            used_fallback = 0
            for section in plan:
                session.execute(
                    fallback_snippet(section.key, slide_data, report_type=report.id)
                )
                used_fallback += 1
            final_count = _slide_count(session)

        out_name = out_pptx.name or f"{report.filename_stem.lower()}.pptx"
        check_out = session.execute(
            "prune_empty_placeholders()\n"
            f"print(check_deck())\nsave_deck({out_name!r})\n"
        )
        pptx_bytes = session.get_binary(out_name)
        out_pptx.parent.mkdir(parents=True, exist_ok=True)
        out_pptx.write_bytes(pptx_bytes)

        if used_model and used_fallback:
            mode: BuildMode = "mixed"
        elif used_model:
            mode = "model"
        else:
            mode = "fallback"

        insufficient = _insufficient_sections(slide_data)
        return {
            "build_mode": mode,
            "slide_count": final_count,
            "bytes": len(pptx_bytes),
            "insufficient_sections": insufficient,
            "path": str(out_pptx),
            "used_model_sections": used_model,
            "used_fallback_sections": used_fallback,
            "plan": [
                {
                    "key": s.key,
                    "slides": [{"title": p.title, "form": p.form} for p in s.slides],
                }
                for s in plan
            ],
            "check_deck_tail": check_out[-1200:],
        }
    finally:
        session.stop()
