"""Compact model input from slide_data — never raw AWS, ARNs, or account IDs."""

from __future__ import annotations

import json
import re
from typing import Any

from agent.llm.guardrails import scrub_secrets

_ACCOUNT_RE = re.compile(r"\b\d{12}\b")
_ARN_RE = re.compile(r"arn:[a-z0-9-]+:", re.I)


class AccountAliaser:
    """Deterministic A01, A02… aliases sorted by account id."""

    def __init__(self, account_ids: list[str]) -> None:
        ordered = sorted({str(a) for a in account_ids if str(a).isdigit()})
        self._id_to_alias = {aid: f"A{i:02d}" for i, aid in enumerate(ordered, start=1)}
        self._alias_to_id = {v: k for k, v in self._id_to_alias.items()}

    def alias(self, account_id: str) -> str:
        return self._id_to_alias.get(str(account_id), str(account_id))

    def resolve(self, alias: str) -> str:
        return self._alias_to_id.get(alias, alias)

    def restore(self, text: str) -> str:
        """Swap model-visible aliases (A01…) back to real ids, on whole tokens only."""
        return re.sub(
            r"(?<![A-Za-z0-9])A\d{2,}(?![A-Za-z0-9])",
            lambda m: self._alias_to_id.get(m.group(0), m.group(0)),
            text or "",
        )

    def rewrite_text(self, text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            return self.alias(m.group(0))

        return _ACCOUNT_RE.sub(repl, text or "")

    def map(self) -> dict[str, str]:
        return dict(self._id_to_alias)


def _alias_obj(obj: Any, aliaser: AccountAliaser) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            key = aliaser.alias(k) if _ACCOUNT_RE.fullmatch(str(k) or "") else k
            out[key] = _alias_obj(v, aliaser)
        return out
    if isinstance(obj, list):
        return [_alias_obj(v, aliaser) for v in obj]
    if isinstance(obj, str):
        return aliaser.rewrite_text(scrub_secrets(obj))
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        # A legitimate 12-digit count (bytes, ids as numbers) must not leak or crash:
        # emit it as an aliased string like any other 12-digit token.
        rendered = json.dumps(obj)
        if _ACCOUNT_RE.search(rendered):
            return aliaser.rewrite_text(rendered)
    return obj


def _harvest_account_ids(slide_data: dict[str, Any]) -> list[str]:
    blob = json.dumps(slide_data, default=str)
    return sorted(set(_ACCOUNT_RE.findall(blob)))


def collect_account_ids(
    slide_data: dict[str, Any], account_ids: list[str] | None = None
) -> list[str]:
    """Every account id the model could see; one list so aliasing is reversible."""
    meta = slide_data.get("meta") or {}
    ids = list(account_ids or meta.get("accounts") or [])
    return sorted(set(str(a) for a in ids) | set(_harvest_account_ids(slide_data)))


def build_digest(
    slide_data: dict[str, Any],
    *,
    max_chars: int,
    account_ids: list[str] | None = None,
    aliaser: AccountAliaser | None = None,
) -> dict[str, Any]:
    """Per-section status, facts, small aggregates, profile — size-bounded."""
    meta = slide_data.get("meta") or {}
    ids = collect_account_ids(slide_data, account_ids)
    aliaser = aliaser or AccountAliaser(ids)
    sections: dict[str, Any] = {}
    excluded = set(meta.get("excluded_sources") or [])
    for key, block in slide_data.items():
        if key in {"meta", "_canonical"} or key in excluded or not isinstance(block, dict):
            continue
        facts = list(block.get("facts") or [])
        # Trim lowest-severity first when oversized later.
        sections[key] = {
            "status": block.get("status"),
            "reason": block.get("reason") or "",
            "facts": facts,
            "profile": block.get("profile") or {},
            "aggregates": _small_aggregates(block),
        }
    digest = {
        "customer": meta.get("customer"),
        "period_label": meta.get("period_label"),
        "accounts": [aliaser.alias(a) for a in ids],
        "sections": sections,
    }
    digest = _alias_obj(digest, aliaser)
    encoded = json.dumps(digest, default=str)
    if len(encoded) <= max_chars:
        _assert_no_secrets(encoded)
        return digest
    # Trim facts by severity: info first, then watch, keep act.
    severity_rank = {"info": 0, "watch": 1, "act": 2}
    for key, sec in sections.items():
        facts = list(sec.get("facts") or [])
        facts.sort(key=lambda f: severity_rank.get(str(f.get("severity") or "info"), 0))
        while facts and len(json.dumps(digest, default=str)) > max_chars:
            facts.pop(0)
            sec["facts"] = facts
            digest["sections"][key] = sec
    encoded = json.dumps(digest, default=str)
    if len(encoded) > max_chars:
        digest = {
            "customer": digest.get("customer"),
            "period_label": digest.get("period_label"),
            "accounts": digest.get("accounts"),
            "sections": {
                k: {
                    "status": v.get("status"),
                    "reason": (v.get("reason") or "")[:120],
                    "facts": (v.get("facts") or [])[:2],
                    "profile": v.get("profile") or {},
                }
                for k, v in sections.items()
            },
        }
    _assert_no_secrets(json.dumps(digest, default=str))
    return digest


def _small_aggregates(block: dict[str, Any]) -> dict[str, Any]:
    data = block.get("data") or {}
    out: dict[str, Any] = {}
    if "by_account" in data:
        rows = list((data.get("by_account") or {}).get("rows") or [])[:5]
        out["top_accounts"] = rows
    if "by_service" in data:
        series = (data.get("by_service") or {}).get("series") or {}
        names = list(series.keys())[:5]
        out["top_services"] = names
    if "by_destination" in data:
        rows = list((data.get("by_destination") or {}).get("rows") or [])[:5]
        out["top_xref"] = rows
    return out


def _assert_no_secrets(text: str) -> None:
    if _ARN_RE.search(text):
        raise AssertionError("digest contains arn:")
    # Aliases are A01 — raw 12-digit should be gone.
    if _ACCOUNT_RE.search(text):
        raise AssertionError("digest contains raw 12-digit account id")
