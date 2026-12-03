"""Deprecated shim — model I/O lives in agent.llm (Phase 6).

# RISK: remove after one release once all callers import agent.llm directly.
"""

from __future__ import annotations

from agent.llm.client import (  # noqa: F401
    extract_chat_completion_text,
    generate_fenced_python,
    resolve_litellm_api_key,
)

__all__ = [
    "extract_chat_completion_text",
    "generate_fenced_python",
    "resolve_litellm_api_key",
]
