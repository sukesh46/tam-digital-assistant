"""Pydantic models matching skills/.../references/data-contract.md."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Status = Literal["ok", "insufficient", "denied", "error"]


class Section(BaseModel):
    status: Status
    reason: str = ""
    how_to_enable: str = ""
    as_of: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class Meta(BaseModel):
    customer: str
    period_label: str
    accounts: list[str]
    generated_at: str


class SlideData(BaseModel):
    meta: Meta
    executive: Section
    coverage: Section
    cost: Section
    commitments: Section
    optimization: Section
    inventory: Section
    trusted_advisor: Section
    security: Section
    support: Section
