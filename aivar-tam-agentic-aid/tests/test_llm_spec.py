"""Phase 6 — DeckSpec authoring + local render_spec (offline, FakeGateway)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RAW = ROOT / "agent/pipeline/normalise/fixtures/raw_all_ok.json"
HELPERS = ROOT / "skills/_shared/scripts/build_helpers.py"
TEMPLATE = ROOT / "skills/sbr-deck-builder/assets/template.pptx"
RENDER = ROOT / "skills/_shared/scripts/render_spec.py"


def _slide_data():
    from agent.pipeline.normalise.build_slide_data import build_slide_data

    return build_slide_data(
        json.loads(RAW.read_text(encoding="utf-8")),
        customer_name="Acme",
        account_ids=["111122223333", "444455556666"],
        period_start="2026-07-01",
        period_end="2026-10-01",
    )


def test_author_deck_spec_falls_back_with_empty_fake() -> None:
    from agent.llm.authoring import author_deck_spec
    from agent.llm.fake import FakeGateway

    slide_data = _slide_data()
    gw = FakeGateway(json_responses=[])  # empty → validation fails → fallback
    spec = author_deck_spec(slide_data, report_type="sbr", gateway=gw)
    assert spec.report_type == "sbr"
    assert len(spec.slides) >= 10


def test_author_and_render_sbr_with_fake_gateway(tmp_path: Path) -> None:
    import importlib.util

    from agent.llm.authoring import author_deck_spec, fallback_spec_for
    from agent.llm.fake import FakeGateway

    spec_loader = importlib.util.spec_from_file_location("render_spec", RENDER)
    assert spec_loader and spec_loader.loader
    render_mod = importlib.util.module_from_spec(spec_loader)
    spec_loader.loader.exec_module(render_mod)

    slide_data = _slide_data()
    # Use deterministic fallback as the FakeGateway payload (full plan).
    canned = fallback_spec_for("sbr", slide_data).model_dump()
    gw = FakeGateway(json_responses=[canned])
    spec = author_deck_spec(slide_data, report_type="sbr", gateway=gw)
    assert len(spec.slides) == len(canned["slides"])

    out = tmp_path / "sbr.pptx"
    count = render_mod.render(
        spec=spec.model_dump(),
        slide_data=slide_data,
        template=TEMPLATE,
        helpers=HELPERS,
        out_pptx=out,
    )
    assert out.exists() and out.stat().st_size > 1000
    assert count == len(spec.slides)
    assert count >= 15


def test_author_and_render_qbr_with_fake_gateway(tmp_path: Path) -> None:
    import importlib.util

    from agent.llm.authoring import author_deck_spec, fallback_spec_for
    from agent.llm.fake import FakeGateway

    spec_loader = importlib.util.spec_from_file_location("render_spec", RENDER)
    assert spec_loader and spec_loader.loader
    render_mod = importlib.util.module_from_spec(spec_loader)
    spec_loader.loader.exec_module(render_mod)

    slide_data = _slide_data()
    canned = fallback_spec_for("qbr", slide_data).model_dump()
    gw = FakeGateway(json_responses=[canned])
    spec = author_deck_spec(slide_data, report_type="qbr", gateway=gw)
    assert spec.report_type == "qbr"

    out = tmp_path / "qbr.pptx"
    count = render_mod.render(
        spec=spec.model_dump(),
        slide_data=slide_data,
        template=TEMPLATE,
        helpers=HELPERS,
        out_pptx=out,
    )
    assert out.exists()
    assert count == len(spec.slides)
    assert count >= 10


def test_spec_path_harness_upload_names() -> None:
    from agent.pipeline.build.interpreter import SPEC_PATH_UPLOAD_NAMES

    assert "render_spec.py" in SPEC_PATH_UPLOAD_NAMES
    assert "deck_spec.json" in SPEC_PATH_UPLOAD_NAMES
    assert RENDER.exists()


def test_deck_spec_rejects_extra_fields() -> None:
    from agent.llm.schemas import DeckSpec
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DeckSpec.model_validate(
            {
                "report_type": "sbr",
                "meta": {},
                "slides": [
                    {
                        "id": "x",
                        "type": "text",
                        "title": "Hi",
                        "extra_field": True,
                    }
                ],
            }
        )


def test_prompt_snapshots_contain_schema_placeholder() -> None:
    from agent.llm.prompts import render_spec_system, render_spec_user

    sys_p = render_spec_system(
        schema_json='{"type":"object"}',
        catalogue_json="[]",
        prompt_version="test-ver",
    )
    assert "test-ver" in sys_p
    assert '{"type":"object"}' in sys_p
    assert "JSON" in sys_p.upper() or "json" in sys_p
    user = render_spec_user(
        digest_json="{}",
        customer="Acme",
        period="Q3",
        planned_slides_json="[]",
    )
    assert "Acme" in user
    assert "Q3" in user
