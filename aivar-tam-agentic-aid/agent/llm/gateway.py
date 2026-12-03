"""Public LLMGateway — the only façade callers should use."""

from __future__ import annotations

import json
from typing import Any, Protocol

from agent.llm.client import chat_completions, generate_fenced_python
from agent.llm.config import LlmConfig, load_llm_config
from agent.llm.models import ModelRole, model_for_role
from config.settings import Settings, load_settings


class LLMGateway(Protocol):
    def complete_text(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> str: ...

    def complete_json(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> dict[str, Any]: ...


class HttpLLMGateway:
    def __init__(
        self,
        cfg: LlmConfig | None = None,
        *,
        settings: Settings | None = None,
        profile: str | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.cfg = cfg or load_llm_config(self.settings)
        self.profile = profile

    def complete_text(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> str:
        model = model_for_role(role, self.cfg)
        return chat_completions(
            cfg=self.cfg,
            model=model,
            system=system,
            user=user,
            profile=self.profile,
            region=self.settings.AWS_REGION,
            job_id=job_id,
            role=role.value,
        )

    def complete_json(
        self,
        *,
        role: ModelRole,
        system: str,
        user: str,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        text = self.complete_text(
            role=role, system=system, user=user, job_id=job_id
        )
        from agent.llm.schemas import parse_deck_spec_json

        # For non-DeckSpec JSON callers, fall back to raw object parse.
        try:
            return parse_deck_spec_json(text).model_dump()
        except Exception:
            start = text.find("{")
            end = text.rfind("}")
            if start < 0 or end < 0:
                raise
            return json.loads(text[start : end + 1])


def complete_text(
    *,
    role: ModelRole,
    system: str,
    user: str,
    job_id: str | None = None,
    gateway: LLMGateway | None = None,
) -> str:
    gw = gateway or HttpLLMGateway()
    return gw.complete_text(role=role, system=system, user=user, job_id=job_id)


def complete_json(
    *,
    role: ModelRole,
    system: str,
    user: str,
    job_id: str | None = None,
    gateway: LLMGateway | None = None,
) -> dict[str, Any]:
    gw = gateway or HttpLLMGateway()
    return gw.complete_json(role=role, system=system, user=user, job_id=job_id)


# Snippet-path compatibility
__all__ = [
    "LLMGateway",
    "HttpLLMGateway",
    "complete_text",
    "complete_json",
    "generate_fenced_python",
    "ModelRole",
]
