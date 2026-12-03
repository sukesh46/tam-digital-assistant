"""Pydantic models matching skills/.../references/data-contract.md (v2)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Status = Literal["ok", "insufficient", "denied", "error"]


class FactModel(BaseModel):
    id: str
    text: str
    value: str | float | int | None = None
    unit: str = ""
    direction: str = "none"
    source: str = ""
    severity: str = "info"
    accounts: list[str] = Field(default_factory=list)


class ProfileModel(BaseModel):
    has_data: bool = False
    row_count: int = 0
    pages_needed: int = 0
    truncated_count: int = 0
    series_count: int = 0
    categories_count: int = 0
    max_label_len: int = 0
    period_points: int = 0


class Section(BaseModel):
    status: Status
    reason: str = ""
    how_to_enable: str = ""
    as_of: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    facts: list[FactModel] = Field(default_factory=list)
    profile: ProfileModel | None = None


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
    cross_account: Section
