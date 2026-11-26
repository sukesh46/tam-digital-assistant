"""Build a QBR deck via Code Interpreter (+ optional Nova snippets)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Literal

from agent.pipeline.build.fallback import SECTION_PLAN, expected_slides_for, fallback_snippet
from agent.pipeline.build.interpreter import InterpreterSession, upload_build_inputs
from agent.pipeline.build.prompts import fenced_instruction, system_prompt, user_prompt_for_section
from config.settings import load_settings

log = logging.getLogger(__name__)

BuildMode = Literal["model", "fallback", "mixed"]

ROOT = Path(__file__).resolve().parents[3]
SKILL_ROOT = ROOT / "skills" / "qbr-deck-builder"


def _load_inline_skill() -> str:
    parts = [
        (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8"),
        (SKILL_ROOT / "references" / "deck-structure.md").read_text(encoding="utf-8"),
        (SKILL_ROOT / "references" / "python-pptx-rules.md").read_text(encoding="utf-8"),
        (SKILL_ROOT / "references" / "insufficient-data.md").read_text(encoding="utf-8"),
    ]
    # Trim data-contract — keep first ~120 lines
    dc = (SKILL_ROOT / "references" / "data-contract.md").read_text(encoding="utf-8")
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


def _converse_fenced(
    *,
    profile: str | None,
    system: str,
    user: str,
) -> str:
    import boto3

    settings = load_settings()
    if profile:
        session = boto3.Session(profile_name=profile, region_name=settings.MODEL_REGION)
    else:
        session = boto3.Session(region_name=settings.MODEL_REGION)
    client = session.client("bedrock-runtime", region_name=settings.MODEL_REGION)
    resp = client.converse(
        modelId=settings.MODEL_ID,
        system=[{"text": system}],
        messages=[
            {
                "role": "user",
                "content": [{"text": user + "\n\n" + fenced_instruction()}],
            }
        ],
        inferenceConfig={"maxTokens": 4096, "temperature": 0.2},
    )
    parts = resp["output"]["message"]["content"]
    return "".join(p.get("text", "") for p in parts if "text" in p)


def _section_json(slide_data: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: slide_data.get(k) for k in keys}


def _slide_count(session: InterpreterSession) -> int:
    out = session.execute(
        "from build_helpers import slide_count\nprint('SLIDE_COUNT', slide_count())\n"
    )
    m = re.search(r"SLIDE_COUNT['\"]?\s*[:=]?\s*(\d+)", out)
    if not m:
        m = re.search(r"SLIDE_COUNT\s+(\d+)", out)
    if not m:
        raise RuntimeError(f"could not parse slide_count from {out[:400]}")
    return int(m.group(1))


def build_deck(
    slide_data: dict[str, Any],
    *,
    out_pptx: Path,
    profile: str | None = None,
    prefer_fallback: bool = False,
    max_model_retries: int = 2,
) -> dict[str, Any]:
    """
    Upload inputs to Code Interpreter, build section-by-section, download pptx.

    Returns result metadata including build_mode and slide_count.
    """
    settings = load_settings()
    template = SKILL_ROOT / "assets" / "template.pptx"
    helpers = SKILL_ROOT / "scripts" / "build_helpers.py"
    skill_text = _load_inline_skill() if settings.SKILL_MODE == "inline" else ""
    sys_p = system_prompt(skill_text=skill_text)

    session = InterpreterSession(profile=profile)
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

        for spec in SECTION_PLAN:
            before = _slide_count(session)
            snippet: str | None = None
            source: str = "fallback"

            if not prefer_fallback and settings.CODE_PROTOCOL in {"tool", "fenced"}:
                # Phase 5: fenced Converse (tool/Strands path added when runtime lands).
                for attempt in range(max_model_retries):
                    try:
                        user = user_prompt_for_section(
                            name=spec.key,
                            slides=list(spec.slides),
                            section_json=_section_json(slide_data, spec.data_keys),
                            customer_name=customer,
                            period_label=period,
                        )
                        text = _converse_fenced(profile=profile, system=sys_p, user=user)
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
                            spec.key,
                            attempt + 1,
                            exc,
                        )
                        snippet = None
                        # If model wiped the deck, restart and rebuild prior sections via fallback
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
                            for prior in SECTION_PLAN:
                                if prior.key == spec.key:
                                    break
                                session.execute(fallback_snippet(prior.key, slide_data))
                                used_fallback += 1
                            before = _slide_count(session)
                if snippet is None:
                    source = "fallback"

            if source == "fallback":
                snippet = fallback_snippet(spec.key, slide_data)
                out = session.execute(snippet)
                if "Traceback" in out:
                    log.error("fallback failed section=%s out=%s", spec.key, out[:800])
                    raise RuntimeError(f"fallback failed for {spec.key}")
                used_fallback += 1

            after = _slide_count(session)
            expected = expected_slides_for(spec.key, slide_data)
            gained = after - before
            log.info(
                "section=%s source=%s slides %+d (expected~%s) total=%s",
                spec.key,
                source,
                gained,
                expected,
                after,
            )
            if gained < 1:
                session.execute(fallback_snippet(spec.key, slide_data))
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
            for spec in SECTION_PLAN:
                session.execute(fallback_snippet(spec.key, slide_data))
                used_fallback += 1
            final_count = _slide_count(session)

        session.execute("prune_empty_placeholders()\nprint(check_deck())\nsave_deck('qbr.pptx')\n")
        pptx_bytes = session.get_binary("qbr.pptx")
        out_pptx.parent.mkdir(parents=True, exist_ok=True)
        out_pptx.write_bytes(pptx_bytes)

        if used_model and used_fallback:
            mode: BuildMode = "mixed"
        elif used_model:
            mode = "model"
        else:
            mode = "fallback"

        insufficient = [
            k
            for k in (
                "cost",
                "commitments",
                "optimization",
                "trusted_advisor",
                "support",
                "inventory",
                "security",
            )
            if (slide_data.get(k) or {}).get("status") != "ok"
        ]
        return {
            "build_mode": mode,
            "slide_count": final_count,
            "bytes": len(pptx_bytes),
            "insufficient_sections": insufficient,
            "path": str(out_pptx),
            "used_model_sections": used_model,
            "used_fallback_sections": used_fallback,
        }
    finally:
        session.stop()
