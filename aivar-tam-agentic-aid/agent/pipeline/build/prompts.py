"""Deprecated shim — prompts live in agent.llm.prompts (Phase 6).

# RISK: remove after one release once all callers import agent.llm.prompts.
"""

from __future__ import annotations

from agent.llm.prompts import (  # noqa: F401
    fenced_instruction,
    system_prompt,
    user_prompt_for_section,
)

__all__ = ["system_prompt", "user_prompt_for_section", "fenced_instruction"]
