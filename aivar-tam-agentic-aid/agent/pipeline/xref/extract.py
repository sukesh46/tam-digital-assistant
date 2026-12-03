"""Pure extractors for account IDs from ARNs, policies, and named fields.

Never regex bare 12-digit numbers over arbitrary text — timestamps and IDs collide.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable
from urllib.parse import unquote

# ASSUMPTION: partition aws only for "normal" commercial ARNs; aws-us-gov / aws-cn
# still parse (capture group works) but callers should flag non-aws partitions.
_ARN_ACCOUNT_RE = re.compile(
    r"arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:(\d{12}):"
)
_ACCOUNT_ID_RE = re.compile(r"^\d{12}$")
_IAM_ACCOUNT_PRINCIPAL_RE = re.compile(
    r"^arn:aws[a-z-]*:iam::(\d{12}):"
)

# Named keys that may hold an account ID or an ARN containing one.
_NAMED_ACCOUNT_KEYS = frozenset(
    {
        "OwnerId",
        "ownerId",
        "AccountId",
        "accountId",
        "AwsAccountId",
        "awsAccountId",
        "ResourceOwnerId",
        "resourceOwnerId",
        "TransitGatewayOwnerId",
        "transitGatewayOwnerId",
        "UserId",
        "userId",
        "Owner",
        "owner",
    }
)
_NAMED_ARN_KEYS = frozenset(
    {
        "Arn",
        "arn",
        "DBClusterArn",
        "DBInstanceArn",
        "roleArn",
        "RoleArn",
        "instanceProfileArn",
        "IamInstanceProfile",
        "ClusterArn",
        "ResourceArn",
        "resourceArn",
        "VpcEndpointId",  # not an ARN — ignored by accounts_in_arn
    }
)


def accounts_in_arn(value: str | None) -> list[str]:
    """Return 12-digit account IDs embedded in ARN strings (may be empty)."""
    if not value or not isinstance(value, str):
        return []
    return list(dict.fromkeys(_ARN_ACCOUNT_RE.findall(value)))


def _is_service_principal(value: str) -> bool:
    return value.endswith(".amazonaws.com") or value == "*"


def _accounts_from_principal(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        if _is_service_principal(value):
            return []
        if _ACCOUNT_ID_RE.match(value):
            return [value]
        m = _IAM_ACCOUNT_PRINCIPAL_RE.match(value)
        if m:
            return [m.group(1)]
        found.extend(accounts_in_arn(value))
        return found
    if isinstance(value, list):
        for item in value:
            found.extend(_accounts_from_principal(item))
    return found


def extract_from_policy(doc: str | dict[str, Any] | None) -> list[str]:
    """Extract account IDs from an IAM/resource policy document.

    URL-decodes string input, walks Principal.AWS and Condition values that look
    like account IDs or IAM ARNs. Ignores ``*`` and service principals.
    """
    if doc is None:
        return []
    if isinstance(doc, str):
        text = unquote(doc.strip())
        try:
            parsed: Any = json.loads(text)
        except json.JSONDecodeError:
            return []
    else:
        parsed = doc
    if not isinstance(parsed, dict):
        return []

    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            # Principal.AWS
            principal = node.get("Principal")
            if isinstance(principal, dict) and "AWS" in principal:
                found.extend(_accounts_from_principal(principal["AWS"]))
            elif isinstance(principal, str):
                found.extend(_accounts_from_principal(principal))
            # Condition blocks often carry aws:SourceAccount / aws:PrincipalAccount
            condition = node.get("Condition")
            if isinstance(condition, dict):
                for _op, kv in condition.items():
                    if not isinstance(kv, dict):
                        continue
                    for key, val in kv.items():
                        key_l = str(key).lower()
                        if "account" in key_l or "arn" in key_l:
                            found.extend(_accounts_from_principal(val))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(parsed)
    return list(dict.fromkeys(found))


def extract_from_named_fields(obj: Any, *, path: str = "") -> list[tuple[str, str]]:
    """Walk a JSON-like object; return (account_id, json_pointer) from named fields only.

    Does **not** scan arbitrary strings for 12-digit sequences.
    """
    out: list[tuple[str, str]] = []

    def add_account(acct: str, ptr: str) -> None:
        if _ACCOUNT_ID_RE.match(acct):
            out.append((acct, ptr))

    def walk(node: Any, ptr: str) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                child = f"{ptr}/{key}" if ptr else f"/{key}"
                if key in _NAMED_ACCOUNT_KEYS and isinstance(val, str):
                    if _ACCOUNT_ID_RE.match(val):
                        add_account(val, child)
                    else:
                        for acct in accounts_in_arn(val):
                            add_account(acct, child)
                elif key in _NAMED_ARN_KEYS or (
                    isinstance(key, str) and key.endswith("Arn")
                ):
                    if isinstance(val, str):
                        for acct in accounts_in_arn(val):
                            add_account(acct, child)
                    elif isinstance(val, dict):
                        # e.g. IamInstanceProfile: {Arn: ...}
                        walk(val, child)
                else:
                    walk(val, child)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{ptr}/{i}")

    walk(obj, path)
    # Dedupe preserving order
    seen: set[tuple[str, str]] = set()
    uniq: list[tuple[str, str]] = []
    for pair in out:
        if pair not in seen:
            seen.add(pair)
            uniq.append(pair)
    return uniq


def extract_accounts_never_from_free_text(text: str) -> list[str]:
    """Explicitly does nothing — free-text 12-digit scans are forbidden.

    Present so tests can pin the invariant.
    """
    _ = text
    return []
