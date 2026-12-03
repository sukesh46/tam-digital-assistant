"""Versioned prompt files + loader."""

from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    path = _DIR / name
    if not path.exists():
        raise FileNotFoundError(path)
    return path.read_text(encoding="utf-8")


def render_spec_system(*, schema_json: str, catalogue_json: str, prompt_version: str) -> str:
    template = load_prompt("spec_system.txt")
    return (
        template.replace("{{PROMPT_VERSION}}", prompt_version)
        .replace("{{SCHEMA}}", schema_json)
        .replace("{{CATALOGUE}}", catalogue_json)
    )


def render_spec_user(
    *,
    digest_json: str,
    customer: str,
    period: str,
    planned_slides_json: str,
) -> str:
    template = load_prompt("spec_user.txt")
    return (
        template.replace("{{DIGEST}}", digest_json)
        .replace("{{CUSTOMER}}", customer)
        .replace("{{PERIOD}}", period)
        .replace("{{PLANNED_SLIDES}}", planned_slides_json)
    )


# ---- Snippet-path prompts (kept for DECK_AUTHORING_MODE=snippets) ------------

def system_prompt(*, skill_text: str) -> str:
    return f"""You write short Python snippets that build a PowerPoint using ONLY the helper
functions described below. You call the tool run_python with the snippet, OR
(when told) reply with exactly one fenced ```python block.
You never invent numbers. You only use values from the JSON you are given.
If a section's status is not "ok", call slide_insufficient with the given
reason. Keep each snippet under 40 lines.
Use the word "customers", never the plural of the boto3 service-handle word.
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
    section_json: dict,
    customer_name: str,
    period_label: str,
    forms: list[str] | None = None,
) -> str:
    import json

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
