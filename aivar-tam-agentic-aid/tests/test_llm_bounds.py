"""A failing or slow gateway can never stall or break a deck build (offline)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from agent.pipeline.build import deck_agent


@dataclass
class _Section:
    key: str
    slides: list = field(default_factory=list)
    data_keys: tuple = ()


class _FakeSession:
    def __init__(self, *a, **k) -> None:  # noqa: ANN002, ANN003
        self.count = 0

    def start(self, **_k) -> None:  # noqa: ANN003
        pass

    def stop(self) -> None:
        pass

    def execute(self, code: str, **_k) -> str:  # noqa: ANN003
        if "slide_count()" in code:
            return f"SLIDE_COUNT={self.count}"
        if "start_deck()" in code and "FALLBACK" not in code:
            self.count = 0
            return ""
        if code == "FALLBACK":
            self.count += 4
        return "ok"

    def get_binary(self, _name: str) -> bytes:
        return b"pptx"


def _prepare(monkeypatch: pytest.MonkeyPatch, calls: list[int], *, error: Exception) -> None:
    sections = [_Section(f"s{i}") for i in range(6)]
    monkeypatch.setattr(deck_agent, "InterpreterSession", _FakeSession)
    monkeypatch.setattr(deck_agent, "upload_build_inputs", lambda *a, **k: None)
    monkeypatch.setattr(deck_agent, "build_plan_for", lambda *a, **k: sections)
    monkeypatch.setattr(deck_agent, "plan_as_prompt_lines", lambda s: [])
    monkeypatch.setattr(deck_agent, "user_prompt_for_section", lambda **k: "u")
    monkeypatch.setattr(deck_agent, "expected_slides_for", lambda *a, **k: 4)
    monkeypatch.setattr(deck_agent, "fallback_snippet", lambda *a, **k: "FALLBACK")
    monkeypatch.setattr(deck_agent, "_insufficient_sections", lambda *_a: [])

    def fail(**_k):  # noqa: ANN003
        calls.append(1)
        raise error

    monkeypatch.setattr(deck_agent, "generate_fenced_python", fail)


def _build(tmp_path: Path):
    return deck_agent.build_deck(
        {"meta": {"customer": "c", "period_label": "p"}},
        out_pptx=tmp_path / "qbr.pptx",
        prefer_fallback=False,
        report_type="qbr",
    )


def test_breaker_stops_asking_the_gateway_after_two_failed_sections(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CODE_PROTOCOL", "fenced")
    calls: list[int] = []
    _prepare(monkeypatch, calls, error=RuntimeError("LLM HTTP 401: bad key"))
    result = _build(tmp_path)
    # 2 sections x 2 attempts, then the remaining 4 sections never reach the gateway.
    assert len(calls) == 4
    assert result["build_mode"] == "fallback"
    assert result["slide_count"] == 24  # every section still produced slides


def test_spent_budget_skips_the_gateway_entirely(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CODE_PROTOCOL", "fenced")
    monkeypatch.setenv("LLM_BUILD_BUDGET_SECONDS", "1")
    calls: list[int] = []
    _prepare(monkeypatch, calls, error=RuntimeError("slow"))
    ticks = iter([0.0] + [1000.0] * 200)
    monkeypatch.setattr(deck_agent.time, "monotonic", lambda: next(ticks))
    result = _build(tmp_path)
    assert calls == []
    assert result["build_mode"] == "fallback"
