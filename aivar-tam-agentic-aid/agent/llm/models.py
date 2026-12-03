"""Approved model roles and routing table."""

from __future__ import annotations

from enum import Enum

from agent.llm.config import LlmConfig


class ModelRole(str, Enum):
    AUTHOR = "author"  # Sonnet 5.5 — spec authoring, executive / recommendations
    LIGHT = "light"  # Haiku 5.5 — cheap repairs


# Role → which config field holds the alias.
ROLE_MODEL_ATTR = {
    ModelRole.AUTHOR: "model_author",
    ModelRole.LIGHT: "model_light",
}

# First repair uses LIGHT; escalation uses AUTHOR.
REPAIR_ROUTE: tuple[ModelRole, ...] = (ModelRole.LIGHT, ModelRole.AUTHOR)


def model_for_role(role: ModelRole, cfg: LlmConfig) -> str:
    name = getattr(cfg, ROLE_MODEL_ATTR[role])
    if not name or name.startswith("PLACEHOLDER") or "TODO" in name.upper():
        raise RuntimeError(
            f"LLM model for role {role.value} is unset "
            f"(# TODO(input-needed): real Sonnet/Haiku gateway aliases)"
        )
    return name
