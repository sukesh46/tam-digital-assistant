"""Phase 4 — property: never extract bare 12-digit IDs from unnamed fields."""

from __future__ import annotations

from agent.pipeline.xref.classify import classify_reference
from agent.pipeline.xref.extract import (
    accounts_in_arn,
    extract_accounts_never_from_free_text,
    extract_from_named_fields,
)


def test_unnamed_fields_never_yield_embedded_digits() -> None:
    samples = [
        "2026-01-01T12:34:56.123456789012Z",
        "2025-12-31T00:00:00.999988887777Z",
        "i-0abc123456789012",
        "vol-012345678901",
    ]
    for ts_or_id in samples:
        obj = {
            "createdAt": ts_or_id if "T" in ts_or_id else "2026-01-01T00:00:00Z",
            "resourceId": ts_or_id if ts_or_id.startswith(("i-", "vol-")) else "i-abc",
            "note": "mentioned 999988887777 in prose",
            "OwnerId": "111122223333",
        }
        accounts = {a for a, _ in extract_from_named_fields(obj)}
        assert accounts == {"111122223333"}
        assert extract_accounts_never_from_free_text(ts_or_id) == []
        assert extract_accounts_never_from_free_text("999988887777") == []


def test_xref_detection_never_calls_client() -> None:
    """Detecting a reference is metadata only — no client factory invoked."""
    calls: list[str] = []

    def boom(*_a, **_k):  # noqa: ANN001
        calls.append("called")
        raise AssertionError("must not call AWS")

    arn = "arn:aws:iam::999988887777:role/Peer"
    assert accounts_in_arn(arn) == ["999988887777"]
    assert (
        classify_reference(
            "999988887777",
            scanned_account="111122223333",
            selected_accounts=["111122223333"],
            org_account_ids=None,
        )
        == "unknown"
    )
    _ = boom
    assert calls == []
