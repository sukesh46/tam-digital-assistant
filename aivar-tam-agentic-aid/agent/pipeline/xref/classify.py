"""Classification ladder for destination accounts (first match wins)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Literal

Classification = Literal[
    "self",
    "in_scope",
    "same_org_out_of_scope",
    "external_org",
    "aws_owned",
    "unknown",
]

_LABELS = {
    "self": "same account",
    "in_scope": "in selection",
    "same_org_out_of_scope": "same organisation, not selected",
    "external_org": "external organisation",
    "aws_owned": "AWS-owned",
    "unknown": "organisation membership unverified",
}

_AWS_OWNED_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "aws_owned_accounts.json"
)


@lru_cache(maxsize=1)
def load_aws_owned_accounts() -> frozenset[str]:
    """TODO(input-needed): populate verified AWS-owned account IDs; ships empty."""
    try:
        raw = json.loads(_AWS_OWNED_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(str(x) for x in raw if str(x).isdigit() and len(str(x)) == 12)


@dataclass(frozen=True)
class ClassifyContext:
    scanned_account: str
    selected_accounts: frozenset[str]
    org_account_ids: frozenset[str] | None  # None => ListAccounts unavailable
    aws_owned: frozenset[str] = frozenset()
    service_principal: bool = False


def classify_reference(
    dst_account: str,
    *,
    scanned_account: str,
    selected_accounts: Iterable[str],
    org_account_ids: Iterable[str] | None,
    aws_owned: Iterable[str] | None = None,
    service_principal: bool = False,
) -> Classification:
    """First-match ladder: self → in_scope → same_org → external → aws_owned → unknown."""
    selected = frozenset(str(a) for a in selected_accounts)
    owned = frozenset(aws_owned) if aws_owned is not None else load_aws_owned_accounts()
    if service_principal:
        return "aws_owned"
    if dst_account == scanned_account:
        return "self"
    if dst_account in selected:
        return "in_scope"
    if org_account_ids is not None:
        org = frozenset(str(a) for a in org_account_ids)
        if dst_account in org:
            return "same_org_out_of_scope"
        if dst_account in owned:
            return "aws_owned"
        return "external_org"
    if dst_account in owned:
        return "aws_owned"
    return "unknown"


def classification_label(kind: Classification) -> str:
    return _LABELS[kind]
