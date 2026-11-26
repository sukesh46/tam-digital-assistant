"""Single source of truth for runtime configuration.

Nothing else in this codebase may read os.environ / os.getenv directly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _require_one_of(name: str, value: str, allowed: frozenset[str]) -> str:
    if value not in allowed:
        raise ValueError(f"{name} must be one of {sorted(allowed)}, got {value!r}")
    return value


@dataclass(frozen=True)
class Settings:
    AWS_REGION: str
    MODEL_ID: str
    MODEL_REGION: str
    SKILL_MODE: str
    CODE_PROTOCOL: str
    STACK_PREFIX: str
    READONLY_ROLE_NAME: str
    DEFAULT_TAM_ID: str
    OWNER_TAG: str
    EXTERNAL_ID_PARAM: str | None
    JOBS_TABLE: str
    OUTPUT_BUCKET: str
    PORTFOLIOS_TABLE: str
    AGENT_RUNTIME_ARN: str
    # Global / single-region AWS APIs (verified endpoints)
    CE_REGION: str
    COH_REGION: str
    SUPPORT_REGION: str
    TRUSTED_ADVISOR_REGION: str
    DECK_PREFER_FALLBACK: str


def load_settings() -> Settings:
    skill_mode = _require_one_of(
        "SKILL_MODE",
        os.getenv("SKILL_MODE", "inline"),
        frozenset({"inline", "plugin"}),
    )
    code_protocol = _require_one_of(
        "CODE_PROTOCOL",
        os.getenv("CODE_PROTOCOL", "tool"),
        frozenset({"tool", "fenced"}),
    )
    external = os.getenv("EXTERNAL_ID_PARAM") or None
    return Settings(
        AWS_REGION=os.getenv("AWS_REGION", "ap-south-1"),
        # Verified: bare amazon.nova-micro-v1:0 rejects on-demand in ap-south-1.
        MODEL_ID=os.getenv("MODEL_ID", "apac.amazon.nova-micro-v1:0"),
        MODEL_REGION=os.getenv("MODEL_REGION", "ap-south-1"),
        SKILL_MODE=skill_mode,
        CODE_PROTOCOL=code_protocol,
        STACK_PREFIX=os.getenv("STACK_PREFIX", "aivar-tam-aid"),
        READONLY_ROLE_NAME=os.getenv("READONLY_ROLE_NAME", "aivar-tam-aid-readonly"),
        DEFAULT_TAM_ID=os.getenv("DEFAULT_TAM_ID", "tam-sukesh"),
        OWNER_TAG=os.getenv("OWNER_TAG", "Sukesh"),
        EXTERNAL_ID_PARAM=external,
        JOBS_TABLE=os.getenv("JOBS_TABLE", ""),
        OUTPUT_BUCKET=os.getenv("OUTPUT_BUCKET", ""),
        PORTFOLIOS_TABLE=os.getenv("PORTFOLIOS_TABLE", ""),
        AGENT_RUNTIME_ARN=os.getenv("AGENT_RUNTIME_ARN", ""),
        # Cost Explorer, Cost Optimization Hub, Support: us-east-1 only.
        # Trusted Advisor API: us-east-1 (not available in ap-south-1).
        CE_REGION=os.getenv("CE_REGION", "us-east-1"),
        COH_REGION=os.getenv("COH_REGION", "us-east-1"),
        SUPPORT_REGION=os.getenv("SUPPORT_REGION", "us-east-1"),
        TRUSTED_ADVISOR_REGION=os.getenv("TRUSTED_ADVISOR_REGION", "us-east-1"),
        # "1" = skip Nova snippets (Phase 5: Micro often needs fallback).
        DECK_PREFER_FALLBACK=os.getenv("DECK_PREFER_FALLBACK", "1"),
    )


settings = load_settings()
