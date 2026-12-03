"""Phase 4 — classification ladder (offline)."""

from __future__ import annotations

import pytest

from agent.pipeline.xref.classify import classify_reference, classification_label


@pytest.mark.parametrize(
    "dst,selected,org,owned,svc,expected",
    [
        ("111122223333", ["111122223333"], ["111122223333"], [], False, "self"),
        ("222233334444", ["111122223333", "222233334444"], ["111122223333", "222233334444", "999900001111"], [], False, "in_scope"),
        ("999900001111", ["111122223333"], ["111122223333", "999900001111"], [], False, "same_org_out_of_scope"),
        ("555566667777", ["111122223333"], ["111122223333"], [], False, "external_org"),
        ("444455556666", ["111122223333"], ["111122223333"], ["444455556666"], False, "aws_owned"),
        ("555566667777", ["111122223333"], None, [], False, "unknown"),
        ("000000000000", ["111122223333"], None, [], True, "aws_owned"),
    ],
)
def test_classify_ladder(
    dst: str,
    selected: list[str],
    org: list[str] | None,
    owned: list[str],
    svc: bool,
    expected: str,
) -> None:
    assert (
        classify_reference(
            dst,
            scanned_account="111122223333",
            selected_accounts=selected,
            org_account_ids=org,
            aws_owned=owned,
            service_principal=svc,
        )
        == expected
    )


def test_unknown_label() -> None:
    assert classification_label("unknown") == "organisation membership unverified"
