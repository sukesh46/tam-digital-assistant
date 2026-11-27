"""Phase 5 — model snippet sanitizer (TDD)."""

from __future__ import annotations

import pytest

from agent.pipeline.build.deck_agent import _sanitize_model_snippet, parse_slide_count


def test_parse_slide_count_handles_newline() -> None:
    raw = (
        '[{"result": {"content": [{"type": "text", "text": "SLIDE_COUNT\\n 2"}], '
        '"structuredContent": {"stdout": "SLIDE_COUNT\\n 2"}}}]'
    )
    assert parse_slide_count(raw) == 2
    assert parse_slide_count("SLIDE_COUNT=22") == 22


def test_strips_start_deck_and_imports() -> None:
    raw = "from build_helpers import *\nstart_deck()\nslide_closing('Thank you')\n"
    out = _sanitize_model_snippet(raw)
    assert "start_deck" not in out
    assert "slide_closing" in out


def test_rejects_cats_kwarg() -> None:
    with pytest.raises(RuntimeError):
        _sanitize_model_snippet("slide_chart_with_insights('t', cats=['a'], series={})")
