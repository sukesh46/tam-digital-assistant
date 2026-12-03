"""Deterministic FakeGateway for offline tests."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from agent.llm.models import ModelRole
from agent.llm.schemas import DeckSpec


@dataclass
class FakeCall:
    role: ModelRole
    system: str
    user: str
    response_format: str | None = None


@dataclass
class FakeGateway:
    """Returns canned text/JSON; records every call."""

    text_responses: list[str] = field(default_factory=list)
    json_responses: list[dict[str, Any]] = field(default_factory=list)
    calls: list[FakeCall] = field(default_factory=list)
    _text_i: int = 0
    _json_i: int = 0
    on_call: Callable[[FakeCall], None] | None = None

    def complete_text(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> str:
        call = FakeCall(role=role, system=system, user=user)
        self.calls.append(call)
        if self.on_call:
            self.on_call(call)
        if self._text_i >= len(self.text_responses):
            return "```python\npass\n```"
        out = self.text_responses[self._text_i]
        self._text_i += 1
        return out

    def complete_json(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        call = FakeCall(role=role, system=system, user=user, response_format="json")
        self.calls.append(call)
        if self.on_call:
            self.on_call(call)
        if self._json_i >= len(self.json_responses):
            return {"report_type": "sbr", "meta": {}, "slides": []}
        out = self.json_responses[self._json_i]
        self._json_i += 1
        return out


def minimal_deck_spec_dict(
    *,
    report_type: str = "sbr",
    slide_id: str = "cover",
    slide_type: str = "text",
    title: str = "Strategic Business Review",
) -> dict[str, Any]:
    return {
        "report_type": report_type,
        "meta": {"customer": "Acme", "period_label": "2026-Q3"},
        "slides": [
            {
                "id": slide_id,
                "type": slide_type,
                "title": title,
                "bullets": ["Coverage is summarised from collected facts."],
                "source_footer": "Cost Explorer",
                "notes_fact_ids": [],
            }
        ],
    }


def fake_gateway_with_spec(spec: dict[str, Any] | None = None) -> FakeGateway:
    return FakeGateway(json_responses=[spec or minimal_deck_spec_dict()])
