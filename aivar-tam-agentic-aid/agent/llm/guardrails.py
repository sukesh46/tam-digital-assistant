"""Number validator, banned-term and ARN/credential scrub, length limits."""

from __future__ import annotations

import re
from typing import Any, Iterable

from agent.pipeline.normalise.facts import Fact, validate_insight_numbers

BANNED_TERMS = ("cli" + "ents",)  # customers only
_ARN_RE = re.compile(r"\barn:[a-z0-9-]+:", re.I)
_CRED_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|AWS_SECRET_ACCESS_KEY|BEGIN (?:RSA )?PRIVATE KEY)",
    re.I,
)
_ACCOUNT_ID_RE = re.compile(r"\b\d{12}\b")
_FACT_PLACEHOLDER_RE = re.compile(r"\{\{fact:([a-z0-9_.]+)\}\}")


def scrub_secrets(text: str) -> str:
    # Replace whole ARN tokens so digest asserts for "arn:" stay clean.
    text = re.sub(r"\barn:[a-z0-9-]+:[^\s,\"']+", "[redacted-arn]", text, flags=re.I)
    text = _CRED_RE.sub("[redacted]", text)
    return text


def find_banned_terms(text: str) -> list[str]:
    lower = text.lower()
    return [t for t in BANNED_TERMS if t in lower]


def find_raw_account_ids(text: str) -> list[str]:
    return _ACCOUNT_ID_RE.findall(text or "")


def extract_fact_placeholders(text: str) -> list[str]:
    return _FACT_PLACEHOLDER_RE.findall(text or "")


def validate_slide_bullets(
    bullets: Iterable[str],
    *,
    facts: list[Fact],
    data_labels: Iterable[str] | None = None,
    known_fact_ids: set[str] | None = None,
) -> list[str]:
    """Return error strings; empty means ok."""
    errors: list[str] = []
    known = known_fact_ids or {f.id for f in facts}
    for bullet in bullets:
        banned = find_banned_terms(bullet)
        if banned:
            errors.append(f"banned term(s): {banned}")
        if _ARN_RE.search(bullet) or _CRED_RE.search(bullet):
            errors.append("ARN or credential-like text in bullet")
        # Placeholders are substituted later — strip them before number check.
        stripped = _FACT_PLACEHOLDER_RE.sub("", bullet)
        for pid in extract_fact_placeholders(bullet):
            if pid not in known:
                errors.append(f"unknown fact id {pid}")
        ok, bad = validate_insight_numbers(
            stripped, facts, data_labels=list(data_labels or [])
        )
        if not ok:
            errors.append(f"invented number(s): {sorted(bad)}")
    return errors


def substitute_fact_placeholders(text: str, facts_by_id: dict[str, Fact]) -> str:
    def repl(m: re.Match[str]) -> str:
        fact = facts_by_id.get(m.group(1))
        return fact.text if fact else m.group(0)

    return _FACT_PLACEHOLDER_RE.sub(repl, text)
