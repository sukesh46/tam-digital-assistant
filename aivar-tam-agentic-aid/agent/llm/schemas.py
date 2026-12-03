"""Pydantic DeckSpec and related schemas (extra=forbid)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class VisualSpec(BaseModel):
    model_config = {"extra": "forbid"}

    kind: str
    data_ref: str
    options: dict[str, Any] = Field(default_factory=dict)


class SlideSpec(BaseModel):
    model_config = {"extra": "forbid"}

    id: str
    type: str
    title: str
    bullets: list[str] = Field(default_factory=list)
    visual: VisualSpec | None = None
    source_footer: str = ""
    notes_fact_ids: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def title_len(cls, v: str) -> str:
        if len(v) > 58:
            raise ValueError("title must be ≤ 58 characters")
        return v

    @field_validator("bullets")
    @classmethod
    def bullets_bounds(cls, v: list[str]) -> list[str]:
        if len(v) > 4:
            raise ValueError("at most 4 bullets")
        for b in v:
            if len(b) > 90:
                raise ValueError("each bullet must be ≤ 90 characters")
        return v


class DeckMeta(BaseModel):
    model_config = {"extra": "forbid"}

    customer: str = ""
    period_label: str = ""


class DeckSpec(BaseModel):
    model_config = {"extra": "forbid"}

    report_type: Literal["sbr", "qbr"]
    meta: DeckMeta = Field(default_factory=DeckMeta)
    slides: list[SlideSpec]

    def to_json_schema(self) -> dict[str, Any]:
        return type(self).model_json_schema()


def parse_deck_spec_json(text: str) -> DeckSpec:
    """Strip fences; take the first JSON object; validate."""
    import json
    import re

    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.I)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object in model reply")
    data = json.loads(cleaned[start : end + 1])
    return DeckSpec.model_validate(data)
