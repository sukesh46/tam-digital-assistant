"""Prompts for the deck-building agent (model writes helper snippets only)."""

from __future__ import annotations

import json
from typing import Any


def system_prompt(*, skill_text: str) -> str:
    return f"""You write short Python snippets that build a PowerPoint using ONLY the helper
functions described below. You call the tool run_python with the snippet, OR
(when told) reply with exactly one fenced ```python block.
You never invent numbers. You only use values from the JSON you are given.
If a section's status is not "ok", call slide_insufficient with the given
reason. Keep each snippet under 40 lines.
Use the word "customers", never "clients".
Never include credentials, ARNs or role names.

Assume `from build_helpers import *` already ran and `start_deck()` already ran.
Do NOT call start_deck() or save_deck(). Do NOT use keyword arguments named cats=
(use positional categories). Call helpers with positional args as in the examples.

{skill_text}
"""


def user_prompt_for_section(
    *,
    name: str,
    slides: list[str],
    section_json: dict[str, Any],
    customer_name: str,
    period_label: str,
    forms: list[str] | None = None,
) -> str:
    """slides may already include '[form]' suffixes from plan_as_prompt_lines."""
    form_line = ""
    if forms:
        form_line = (
            "DECIDED FORMS (do not substitute another form): "
            + ", ".join(forms)
            + "\n"
        )
    return (
        f"SECTION: {name}\n"
        f"SLIDES TO BUILD (in order, with the decided form): {slides}\n"
        f"{form_line}"
        f"DATA (JSON): {json.dumps(section_json, default=str)}\n"
        f"CUSTOMER: {customer_name}   PERIOD: {period_label}\n"
        "Build these slides now.\n"
    )


def fenced_instruction() -> str:
    return (
        "Reply with exactly one fenced python code block and nothing else. "
        "Do not call tools. The harness will execute the block."
    )
