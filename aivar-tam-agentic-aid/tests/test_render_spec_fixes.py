"""render_spec must produce real content (facts, agenda, KPIs, charts), not stubs."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from pptx import Presentation

from tests.test_llm_spec import HELPERS, RENDER, TEMPLATE, _slide_data


def _render_mod():
    loader = importlib.util.spec_from_file_location("render_spec", RENDER)
    mod = importlib.util.module_from_spec(loader)  # type: ignore[arg-type]
    loader.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _deck(tmp_path: Path, spec: dict, data: dict | None = None, name: str = "o.pptx"):
    out = tmp_path / name
    _render_mod().render(
        spec=spec, slide_data=data or _slide_data(), template=TEMPLATE, helpers=HELPERS, out_pptx=out
    )
    return Presentation(out)


def _slide_texts(slide) -> str:
    parts = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            parts.append(sh.text_frame.text)
        if sh.has_table:
            parts.extend(c.text for r in sh.table.rows for c in r.cells)
    return "\n".join(parts)


def _all_text(prs) -> str:
    return "\n".join(_slide_texts(s) for s in prs.slides)


def _spec(slides: list[dict], report_type: str = "sbr") -> dict:
    return {"report_type": report_type, "meta": {"customer": "Acme", "period_label": "2026-Q3"}, "slides": slides}


def _slide(**kw) -> dict:
    base = {"id": "x.y", "type": "text", "title": "T", "bullets": [], "source_footer": "", "notes_fact_ids": []}
    base.update(kw)
    return base


def test_fact_placeholders_are_substituted_not_rendered_literally(tmp_path) -> None:
    data = _slide_data()
    fact = data["cost"]["facts"][0]
    prs = _deck(tmp_path, _spec([_slide(title="Spend", bullets=["Note {{fact:%s}}" % fact["id"]])]), data)
    text = _all_text(prs)
    assert "{{" not in text
    assert fact["text"] in text


def test_unknown_placeholder_never_leaks_literal_braces(tmp_path) -> None:
    prs = _deck(tmp_path, _spec([_slide(title="Spend", bullets=["Up {{fact:nope.missing}} today"])]))
    assert "{{" not in _all_text(prs)


def test_agenda_is_built_from_the_spec_sections(tmp_path) -> None:
    prs = _deck(tmp_path, _spec([
        _slide(title="Agenda", type="text"),
        _slide(title="Section: Alpha"),
        _slide(title="Section: Beta"),
    ]))
    text = _slide_texts(prs.slides[0])
    assert "Alpha" in text and "Beta" in text
    assert "Executive Overview" not in text  # no hard-coded SBR agenda


def test_kpi_slide_shows_real_fact_values_not_placeholders(tmp_path) -> None:
    prs = _deck(tmp_path, _spec([_slide(
        id="cost.kpi", type="kpi", title="Executive KPIs",
        bullets=["From collected facts."],
        visual={"kind": "kpi", "data_ref": "cost", "options": {}},
    )]))
    text = _slide_texts(prs.slides[0])
    assert "n/a" not in text
    assert "$" in text  # latest spend formatted from the fact value


def test_insufficient_slide_uses_the_sections_reason(tmp_path) -> None:
    data = _slide_data()
    data["support"].update(status="insufficient", reason="Support needs a Business plan.",
                           how_to_enable="Upgrade the support plan.")
    prs = _deck(tmp_path, _spec([_slide(id="support.cases", type="insufficient",
                                         title="Support by category", bullets=["x"])]), data)
    text = _slide_texts(prs.slides[0])
    assert "Support needs a Business plan." in text
    assert "Upgrade the support plan." in text


def test_chart_without_data_ref_falls_back_to_the_titles_series(tmp_path) -> None:
    data = _slide_data()
    expected = data["cost"]["data"]["monthly"]["categories"]
    prs = _deck(tmp_path, _spec([_slide(id="cost.m", type="chart", title="Monthly spend", bullets=["a"])]), data)
    chart = next(sh.chart for sh in prs.slides[0].shapes if sh.has_chart)
    assert list(chart.plots[0].categories) == expected


def test_commitments_chart_reads_series_stored_on_the_section(tmp_path) -> None:
    data = _slide_data()
    cats = data["commitments"]["data"]["categories"]
    spec = _spec([_slide(id="commitments.c", type="chart", title="Commitments", bullets=["a"],
                         visual={"kind": "line", "data_ref": "commitments", "options": {}})])
    prs = _deck(tmp_path, spec, data)
    chart = next(sh.chart for sh in prs.slides[0].shapes if sh.has_chart)
    assert list(chart.plots[0].categories) == cats


def test_render_leaves_no_template_copy_in_the_callers_directory(tmp_path, monkeypatch) -> None:
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    _deck(tmp_path, _spec([_slide(title="Hello", bullets=["x"])]))
    assert not (work / "template.pptx").exists()
    assert list(work.iterdir()) == []


def test_spec_path_result_has_everything_the_orchestrator_and_publish_need(monkeypatch, tmp_path) -> None:
    """The spec path used to omit insufficient_sections → KeyError at publish."""
    import agent.pipeline.build.deck_agent as deck_agent
    from agent.llm.fake import FakeGateway

    class FakeSession:
        def __init__(self, **_kw) -> None: ...
        def start(self, **_kw) -> None: ...
        def execute(self, _code: str, **_kw) -> str:
            return "SLIDE_COUNT=21\nRENDER_RC=0"
        def get_binary(self, _name: str) -> bytes:
            return b"PK-fake"
        def stop(self) -> None: ...

    monkeypatch.setattr(deck_agent, "InterpreterSession", FakeSession)
    monkeypatch.setattr(deck_agent, "upload_build_inputs", lambda *a, **k: None)
    monkeypatch.setattr(
        deck_agent, "load_settings",
        lambda: type("S", (), {"DECK_AUTHORING_MODE": "spec", "DECK_PREFER_FALLBACK": "0"})(),
    )
    data = _slide_data()
    data["support"].update(status="insufficient")
    result = deck_agent.build_deck(
        data, out_pptx=tmp_path / "sbr.pptx", report_type="sbr", gateway=FakeGateway()
    )
    assert "support" in result["insufficient_sections"]
    assert result["slide_count"] == 21
    assert result["build_mode"] == "spec"
