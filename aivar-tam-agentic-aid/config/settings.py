"""Single source of truth for runtime configuration (v2).

Nothing else in this codebase may read os.environ / os.getenv directly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _require_one_of(name: str, value: str, allowed: frozenset[str]) -> str:
    if value not in allowed:
        raise ValueError(f"{name} must be one of {sorted(allowed)}, got {value!r}")
    return value


def _positive_int(name: str, raw: str, *, minimum: int = 1) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    AWS_REGION: str
    MODEL_ID: str
    MODEL_REGION: str
    MODEL_PROVIDER: str
    LITELLM_BASE_URL: str
    LITELLM_MODEL: str
    LITELLM_API_KEY: str
    LITELLM_SECRET_ARN: str
    SKILL_MODE: str
    CODE_PROTOCOL: str
    EXECUTION_MODE: str
    STACK_PREFIX: str
    READONLY_ROLE_NAME: str
    RUNTIME_ROLE_NAME: str
    MAX_ACCOUNTS: int  # deprecated alias of MAX_ACCOUNTS_PER_JOB
    MAX_ACCOUNTS_PER_JOB: int  # SKELETON: set from benchmarks
    MICROVM_CAP: int
    ACCOUNTS_PER_MICROVM: int
    THREAD_POOL_WORKERS: int
    COLLECT_GLOBAL_WORKERS: int
    COLLECT_PER_ACCOUNT_CONCURRENCY: int
    COLLECT_SERVICE_CE_CONCURRENCY: int
    COLLECT_SERVICE_SUPPORT_CONCURRENCY: int
    PER_ACCOUNT_REGION_CAP: int
    COLLECT_DEADLINE_SECONDS: int
    COLLECT_SFN_TASK_TIMEOUT_SECONDS: int
    COLLECT_SFN_TASK_ATTEMPTS: int
    COLLECT_MAX_PAGES: int
    IAM_REPORT_DEADLINE_SECONDS: int
    # 0 = off (default). Per-resource policy calls for xref; deterministic sample.
    XREF_POLICY_SAMPLE_CAP: int
    MAX_MONTHS: int
    DEFAULT_TAM_ID: str
    OWNER_TAG: str
    EXTERNAL_ID_PARAM_PREFIX: str
    JOBS_TABLE: str
    OUTPUT_BUCKET: str
    PORTFOLIOS_TABLE: str  # deprecated: prefer REGISTRY_TABLE
    REGISTRY_TABLE: str
    CUSTOMERS_TABLE: str
    # off | external_id — ExternalId AssumeRole path (Phase 7.5)
    CROSS_ACCOUNT_MODE: str
    AGENT_RUNTIME_ARN: str
    COLLECT_STATE_MACHINE_ARN: str
    # Global / single-region AWS APIs (verified endpoints)
    CE_REGION: str
    COH_REGION: str
    SUPPORT_REGION: str
    TRUSTED_ADVISOR_REGION: str
    DECK_PREFER_FALLBACK: str
    # TODO(input-needed): gateway URL/key — placeholders until supplied.
    AI_GATEWAY_BASE_URL: str  # deprecated alias of LLM_GATEWAY_BASE_URL
    AI_GATEWAY_API_KEY: str  # deprecated alias of LLM_GATEWAY_API_KEY
    LLM_GATEWAY_BASE_URL: str
    LLM_GATEWAY_API_KEY: str
    LLM_GATEWAY_SECRET_ARN: str
    LLM_MODEL_AUTHOR: str  # Sonnet 5.5 alias — TODO(input-needed)
    LLM_MODEL_LIGHT: str  # Haiku 5.5 alias — TODO(input-needed)
    LLM_TIMEOUT_SECONDS: int
    LLM_MAX_ATTEMPTS: int
    LLM_DIGEST_MAX_CHARS: int
    LLM_PROMPT_VERSION: str
    DECK_AUTHORING_MODE: str  # spec | snippets

    @property
    def display_model_id(self) -> str:
        """Model id shown in health / UI — LiteLLM model when that provider is active."""
        if self.MODEL_PROVIDER == "litellm" and self.LITELLM_MODEL:
            return self.LITELLM_MODEL
        if self.LLM_MODEL_AUTHOR and not self.LLM_MODEL_AUTHOR.startswith("PLACEHOLDER"):
            return self.LLM_MODEL_AUTHOR
        return self.MODEL_ID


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
    execution_mode = _require_one_of(
        "EXECUTION_MODE",
        os.getenv("EXECUTION_MODE", "threads"),
        frozenset({"threads", "microvm"}),
    )
    model_provider = _require_one_of(
        "MODEL_PROVIDER",
        os.getenv("MODEL_PROVIDER", "bedrock"),
        frozenset({"bedrock", "litellm", "gateway"}),
    )
    authoring_mode = _require_one_of(
        "DECK_AUTHORING_MODE",
        os.getenv("DECK_AUTHORING_MODE", "snippets"),
        frozenset({"spec", "snippets"}),
    )
    cross_account_mode = _require_one_of(
        "CROSS_ACCOUNT_MODE",
        os.getenv("CROSS_ACCOUNT_MODE", "off"),
        frozenset({"off", "external_id"}),
    )
    llm_base = (
        os.getenv("LLM_GATEWAY_BASE_URL")
        or os.getenv("AI_GATEWAY_BASE_URL")
        or "https://PLACEHOLDER-ai-gateway.example"
    ).rstrip("/")
    llm_key = (
        os.getenv("LLM_GATEWAY_API_KEY")
        or os.getenv("AI_GATEWAY_API_KEY")
        or "PLACEHOLDER_AI_GATEWAY_KEY"
    )
    return Settings(
        AWS_REGION=os.getenv("AWS_REGION", "ap-south-1"),
        # VERIFY (live, 2026-11): bare amazon.nova-micro-v1:0 rejects on-demand
        # in ap-south-1. Default to the APAC inference profile; override via MODEL_ID.
        # Member us-east-1 + LiteLLM deploy sets MODEL_PROVIDER=litellm and
        # MODEL_ID/LITELLM_MODEL to the Sonnet 5.5 profile/alias.
        MODEL_ID=os.getenv("MODEL_ID", "apac.amazon.nova-micro-v1:0"),
        MODEL_REGION=os.getenv("MODEL_REGION", "ap-south-1"),
        MODEL_PROVIDER=model_provider,
        LITELLM_BASE_URL=os.getenv("LITELLM_BASE_URL", "").rstrip("/"),
        LITELLM_MODEL=os.getenv("LITELLM_MODEL", ""),
        # Local/dev only. Prefer LITELLM_SECRET_ARN in deployed runtimes.
        LITELLM_API_KEY=os.getenv("LITELLM_API_KEY", ""),
        LITELLM_SECRET_ARN=os.getenv("LITELLM_SECRET_ARN", ""),
        SKILL_MODE=skill_mode,
        CODE_PROTOCOL=code_protocol,
        EXECUTION_MODE=execution_mode,
        STACK_PREFIX=os.getenv("STACK_PREFIX", "aivar-tam-aid"),
        READONLY_ROLE_NAME=os.getenv(
            "READONLY_ROLE_NAME", "AivarTAM-ReadOnly-Review"
        ),
        RUNTIME_ROLE_NAME=os.getenv(
            "RUNTIME_ROLE_NAME", "aivar-tam-aid-runtime-role"
        ),
        MAX_ACCOUNTS_PER_JOB=_positive_int(
            "MAX_ACCOUNTS_PER_JOB",
            # SKELETON: provisional 60 from brief; MAX_ACCOUNTS is a deprecated alias.
            os.getenv("MAX_ACCOUNTS_PER_JOB")
            or os.getenv("MAX_ACCOUNTS", "60"),
        ),
        MAX_ACCOUNTS=_positive_int(
            "MAX_ACCOUNTS",
            os.getenv("MAX_ACCOUNTS_PER_JOB")
            or os.getenv("MAX_ACCOUNTS", "60"),
        ),
        MICROVM_CAP=_positive_int(
            "MICROVM_CAP", os.getenv("MICROVM_CAP", "20")
        ),
        ACCOUNTS_PER_MICROVM=_positive_int(
            "ACCOUNTS_PER_MICROVM", os.getenv("ACCOUNTS_PER_MICROVM", "1")
        ),
        THREAD_POOL_WORKERS=_positive_int(
            "THREAD_POOL_WORKERS", os.getenv("THREAD_POOL_WORKERS", "6")
        ),
        COLLECT_GLOBAL_WORKERS=_positive_int(
            "COLLECT_GLOBAL_WORKERS",
            os.getenv("COLLECT_GLOBAL_WORKERS", "6"),
        ),
        COLLECT_PER_ACCOUNT_CONCURRENCY=_positive_int(
            "COLLECT_PER_ACCOUNT_CONCURRENCY",
            os.getenv("COLLECT_PER_ACCOUNT_CONCURRENCY", "4"),
        ),
        COLLECT_SERVICE_CE_CONCURRENCY=_positive_int(
            "COLLECT_SERVICE_CE_CONCURRENCY",
            os.getenv("COLLECT_SERVICE_CE_CONCURRENCY", "2"),
        ),
        COLLECT_SERVICE_SUPPORT_CONCURRENCY=_positive_int(
            "COLLECT_SERVICE_SUPPORT_CONCURRENCY",
            os.getenv("COLLECT_SERVICE_SUPPORT_CONCURRENCY", "2"),
        ),
        PER_ACCOUNT_REGION_CAP=_positive_int(
            "PER_ACCOUNT_REGION_CAP", os.getenv("PER_ACCOUNT_REGION_CAP", "4")
        ),
        COLLECT_DEADLINE_SECONDS=_positive_int(
            "COLLECT_DEADLINE_SECONDS",
            os.getenv("COLLECT_DEADLINE_SECONDS", "600"),
        ),
        COLLECT_SFN_TASK_TIMEOUT_SECONDS=_positive_int(
            "COLLECT_SFN_TASK_TIMEOUT_SECONDS",
            os.getenv("COLLECT_SFN_TASK_TIMEOUT_SECONDS", "900"),
        ),
        COLLECT_SFN_TASK_ATTEMPTS=_positive_int(
            "COLLECT_SFN_TASK_ATTEMPTS",
            os.getenv("COLLECT_SFN_TASK_ATTEMPTS", "3"),
        ),
        COLLECT_MAX_PAGES=_positive_int(
            "COLLECT_MAX_PAGES",
            os.getenv("COLLECT_MAX_PAGES", "100"),
        ),
        IAM_REPORT_DEADLINE_SECONDS=_positive_int(
            "IAM_REPORT_DEADLINE_SECONDS",
            os.getenv("IAM_REPORT_DEADLINE_SECONDS", "60"),
        ),
        # minimum 0 — off by default (expensive per-resource policy calls).
        XREF_POLICY_SAMPLE_CAP=_positive_int(
            "XREF_POLICY_SAMPLE_CAP",
            os.getenv("XREF_POLICY_SAMPLE_CAP", "0"),
            minimum=0,
        ),
        MAX_MONTHS=_positive_int("MAX_MONTHS", os.getenv("MAX_MONTHS", "12")),
        DEFAULT_TAM_ID=os.getenv("DEFAULT_TAM_ID", "tam-test-001"),
        OWNER_TAG=os.getenv("OWNER_TAG", "Sukesh"),
        EXTERNAL_ID_PARAM_PREFIX=os.getenv(
            "EXTERNAL_ID_PARAM_PREFIX", "/aivar-tam-aid/external-id"
        ),
        JOBS_TABLE=os.getenv("JOBS_TABLE", ""),
        OUTPUT_BUCKET=os.getenv("OUTPUT_BUCKET", ""),
        PORTFOLIOS_TABLE=os.getenv("PORTFOLIOS_TABLE", ""),
        REGISTRY_TABLE=os.getenv("REGISTRY_TABLE", ""),
        CUSTOMERS_TABLE=os.getenv("CUSTOMERS_TABLE", ""),
        CROSS_ACCOUNT_MODE=cross_account_mode,
        AGENT_RUNTIME_ARN=os.getenv("AGENT_RUNTIME_ARN", ""),
        COLLECT_STATE_MACHINE_ARN=os.getenv("COLLECT_STATE_MACHINE_ARN", ""),
        # Cost Explorer, Cost Optimization Hub, Support: us-east-1 only.
        # Trusted Advisor API: us-east-1 (not available in ap-south-1).
        CE_REGION=os.getenv("CE_REGION", "us-east-1"),
        COH_REGION=os.getenv("COH_REGION", "us-east-1"),
        SUPPORT_REGION=os.getenv("SUPPORT_REGION", "us-east-1"),
        TRUSTED_ADVISOR_REGION=os.getenv("TRUSTED_ADVISOR_REGION", "us-east-1"),
        # "1" = prefer deterministic fallback snippets (useful while Nova Micro
        # tool-calling is unreliable). Override to "0" for the model path.
        DECK_PREFER_FALLBACK=os.getenv("DECK_PREFER_FALLBACK", "1"),
        # TODO(input-needed): replace placeholders when gateway URL/key are supplied.
        AI_GATEWAY_BASE_URL=llm_base,
        AI_GATEWAY_API_KEY=llm_key,
        LLM_GATEWAY_BASE_URL=llm_base,
        LLM_GATEWAY_API_KEY=llm_key,
        LLM_GATEWAY_SECRET_ARN=os.getenv("LLM_GATEWAY_SECRET_ARN")
        or os.getenv("LITELLM_SECRET_ARN", ""),
        # TODO(input-needed): real Sonnet 5.5 / Haiku 5.5 gateway aliases.
        LLM_MODEL_AUTHOR=os.getenv(
            "LLM_MODEL_AUTHOR", "PLACEHOLDER_SONNET_5_5"
        ),
        LLM_MODEL_LIGHT=os.getenv(
            "LLM_MODEL_LIGHT", "PLACEHOLDER_HAIKU_5_5"
        ),
        LLM_TIMEOUT_SECONDS=_positive_int(
            "LLM_TIMEOUT_SECONDS", os.getenv("LLM_TIMEOUT_SECONDS", "120")
        ),
        LLM_MAX_ATTEMPTS=_positive_int(
            "LLM_MAX_ATTEMPTS", os.getenv("LLM_MAX_ATTEMPTS", "4")
        ),
        LLM_DIGEST_MAX_CHARS=_positive_int(
            "LLM_DIGEST_MAX_CHARS",
            os.getenv("LLM_DIGEST_MAX_CHARS", "12000"),
        ),
        LLM_PROMPT_VERSION=os.getenv("LLM_PROMPT_VERSION", "2026-12-04.1"),
        DECK_AUTHORING_MODE=authoring_mode,
    )


settings = load_settings()
