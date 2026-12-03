"""Phase 4 — xref extractors (offline, pure)."""

from __future__ import annotations

import json
from pathlib import Path

from agent.pipeline.xref.extract import (
    accounts_in_arn,
    extract_accounts_never_from_free_text,
    extract_from_named_fields,
    extract_from_policy,
)

FIX = Path(__file__).resolve().parent / "fixtures" / "xref"


def test_accounts_in_arn_commercial() -> None:
    arn = "arn:aws:rds:us-east-1:123456789012:cluster:my-cluster"
    assert accounts_in_arn(arn) == ["123456789012"]


def test_accounts_in_arn_govcloud_and_china_parse_but_flagged() -> None:
    # ASSUMPTION: partition aws only for production labelling; still parse IDs.
    gov = "arn:aws-us-gov:iam::123456789012:role/Admin"
    cn = "arn:aws-cn:s3:::bucket"
    assert accounts_in_arn(gov) == ["123456789012"]
    # China S3 ARN often omits account — empty is fine
    assert accounts_in_arn(cn) == []


def test_policy_url_encoded() -> None:
    raw = (FIX / "policy_url_encoded.json").read_text(encoding="utf-8").strip().strip('"')
    # fixture file is a JSON string value
    doc = json.loads((FIX / "policy_url_encoded.json").read_text(encoding="utf-8"))
    assert extract_from_policy(doc) == ["999988887777"]
    _ = raw


def test_policy_wildcard_and_service_principal_ignored() -> None:
    wild = json.loads((FIX / "policy_wildcard.json").read_text(encoding="utf-8"))
    svc = json.loads((FIX / "policy_service_principal.json").read_text(encoding="utf-8"))
    assert extract_from_policy(wild) == []
    assert extract_from_policy(svc) == []


def test_policy_condition_source_account() -> None:
    doc = json.loads((FIX / "policy_condition_account.json").read_text(encoding="utf-8"))
    assert extract_from_policy(doc) == ["111122223333"]


def test_named_fields_only_not_free_text() -> None:
    obj = {
        "createdAt": "2026-01-01T12:34:56.123456789012Z",  # embeds 12 digits
        "resourceId": "i-0abc123456789012",  # looks numeric-ish
        "OwnerId": "555566667777",
        "DBClusterArn": "arn:aws:rds:us-east-1:888877776666:cluster:x",
        "note": "account 999988887777 is mentioned in prose",
    }
    pairs = extract_from_named_fields(obj)
    accounts = {a for a, _ in pairs}
    assert "555566667777" in accounts
    assert "888877776666" in accounts
    # Must NOT pick timestamp / prose / resource id bare digits
    assert "123456789012" not in accounts
    assert "999988887777" not in accounts


def test_free_text_extractor_is_noop() -> None:
    assert extract_accounts_never_from_free_text("call 123456789012 now") == []
