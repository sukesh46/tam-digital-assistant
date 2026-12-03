"""Number validator, banned-term and ARN/credential scrub, length limits."""

from __future__ import annotations

import re
from typing import Any, Iterable

from agent.pipeline.normalise.facts import Fact, find_invented_numbers

BANNED_TERMS = ("cli" + "ents",)  # customers only
_ARN_RE = re.compile(r"\barn:[a-z0-9-]+:", re.I)
_CRED_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|AWS_SECRET_ACCESS_KEY|BEGIN (?:RSA )?PRIVATE KEY)",
    re.I,
)
_ACCOUNT_ID_RE = re.compile(r"\b\d{12}\b")
# Detection is case-insensitive on purpose: a mis-cased id must be reported as an
# unknown fact (and never silently rendered as literal "{{fact:...}}" text).
_FACT_PLACEHOLDER_RE = re.compile(r"\{\{\s*fact\s*:\s*([A-Za-z0-9_.\-]+)\s*\}\}", re.I)
_ALIAS_RE = re.compile(r"(?<![A-Za-z0-9])A\d{2,}(?![A-Za-z0-9])")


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


def _check_text(
    text: str,
    *,
    facts: list[Fact],
    known: set[str],
    data_labels: Iterable[str] | None,
    allow_placeholders: bool,
    allow_aliases: bool,
) -> list[str]:
    errors: list[str] = []
    banned = find_banned_terms(text)
    if banned:
        errors.append(f"banned term(s): {banned}")
    if _ARN_RE.search(text) or _CRED_RE.search(text):
        errors.append("ARN or credential-like text")
    if _ACCOUNT_ID_RE.search(text):
        errors.append("raw 12-digit account id")
    if not allow_aliases and _ALIAS_RE.search(text):
        errors.append("account alias in a title (aliases/ids belong in tables)")
    placeholders = extract_fact_placeholders(text)
    if placeholders and not allow_placeholders:
        errors.append("fact placeholders are not allowed here")
    for pid in placeholders:
        if pid not in known:
            errors.append(f"unknown fact id {pid}")
    # Placeholders are substituted later, so strip them before the number check.
    stripped = _FACT_PLACEHOLDER_RE.sub("", text)
    invented = find_invented_numbers(stripped, facts, data_labels=list(data_labels or []))
    if invented:
        errors.append(f"invented number(s): {invented}")
    return errors


def validate_slide_bullets(
    bullets: Iterable[str],
    *,
    facts: list[Fact],
    data_labels: Iterable[str] | None = None,
    known_fact_ids: set[str] | None = None,
) -> list[str]:
    """Return error strings; empty means ok. Bullets may use {{fact:id}} and aliases."""
    known = known_fact_ids or {f.id for f in facts}
    errors: list[str] = []
    for bullet in bullets:
        errors.extend(
            _check_text(
                bullet, facts=facts, known=known, data_labels=data_labels,
                allow_placeholders=True, allow_aliases=True,
            )
        )
    return errors


def validate_title(
    title: str,
    *,
    facts: list[Fact],
    data_labels: Iterable[str] | None = None,
    known_fact_ids: set[str] | None = None,
) -> list[str]:
    """Titles: same rules as bullets, but no placeholders (length) and no account ids/aliases."""
    known = known_fact_ids or {f.id for f in facts}
    return _check_text(
        title, facts=facts, known=known, data_labels=data_labels,
        allow_placeholders=False, allow_aliases=False,
    )


def validate_footer(text: str) -> list[str]:
    errors: list[str] = []
    if find_banned_terms(text):
        errors.append("banned term in source footer")
    if _ARN_RE.search(text) or _CRED_RE.search(text) or _ACCOUNT_ID_RE.search(text):
        errors.append("ARN, credential or account id in source footer")
    return errors


def substitute_fact_placeholders(text: str, facts_by_id: dict[str, Fact]) -> str:
    def repl(m: re.Match[str]) -> str:
        fact = facts_by_id.get(m.group(1))
        return fact.text if fact else m.group(0)

    return _FACT_PLACEHOLDER_RE.sub(repl, text)
