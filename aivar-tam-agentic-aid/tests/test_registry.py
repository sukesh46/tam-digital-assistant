"""Phase 7 — registry keys, version bump, mode rules, requested_by (TDD)."""

from __future__ import annotations

import pytest

from backend.api.registry import (
    ACCOUNT_RE,
    FakeRegistryStore,
    ManagementModeResult,
    OrgMeta,
    RegistryAccount,
    account_pk,
    account_sk,
    org_meta_sk,
    org_pk,
    resolve_management_mode,
    sanitize_requested_by,
    version_pk,
    version_sk,
)


def test_key_helpers() -> None:
    assert org_pk("acme") == "ORG#acme"
    assert org_meta_sk() == "META"
    assert account_sk("111122223333") == "ACCT#111122223333"
    assert account_pk("111122223333") == "ACCT#111122223333"
    assert version_pk() == "REGISTRY"
    assert version_sk() == "VERSION"
    assert ACCOUNT_RE.match("111122223333")
    assert not ACCOUNT_RE.match("111")


def test_fake_store_version_bumps_on_write() -> None:
    store = FakeRegistryStore()
    assert store.get_version() == (0, None)
    store.put_org(
        OrgMeta(
            org_id="acme",
            display_name="Acme Corp",
            management_id="111122223333",
            management_status="verified",
        )
    )
    v1, _ = store.get_version()
    assert v1 == 1
    store.put_account(
        org_id="acme",
        account=RegistryAccount(
            account_id="444455556666",
            name="Workload",
            status="verified",
        ),
    )
    v2, updated = store.get_version()
    assert v2 == 2
    assert updated


def test_account_belongs_to_exactly_one_org() -> None:
    store = FakeRegistryStore()
    store.put_org(OrgMeta(org_id="a", display_name="A"))
    store.put_org(OrgMeta(org_id="b", display_name="B"))
    store.put_account(
        org_id="a",
        account=RegistryAccount(account_id="111122223333", name="One"),
    )
    with pytest.raises(ValueError, match="already belongs"):
        store.put_account(
            org_id="b",
            account=RegistryAccount(account_id="111122223333", name="Dup"),
        )


def test_rejects_bad_account_id() -> None:
    store = FakeRegistryStore()
    store.put_org(OrgMeta(org_id="a", display_name="A"))
    with pytest.raises(ValueError, match="12"):
        store.put_account(
            org_id="a",
            account=RegistryAccount(account_id="bad", name="x"),
        )


def test_list_registry_shape() -> None:
    store = FakeRegistryStore()
    store.put_org(
        OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="verified",
        )
    )
    store.put_account(
        org_id="acme",
        account=RegistryAccount(account_id="444455556666", name="App"),
    )
    body = store.list_registry()
    assert body["version"] == 2
    assert body["organisations"][0]["org_id"] == "acme"
    assert body["organisations"][0]["accounts"][0]["account_id"] == "444455556666"


def test_mode_user_opted_out() -> None:
    orgs = [
        OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="verified",
        )
    ]
    accounts = {"444455556666": "acme"}
    out = resolve_management_mode(
        use_management=False,
        selected_account_ids=["444455556666"],
        org_by_id={o.org_id: o for o in orgs},
        account_to_org=accounts,
    )
    assert out == ManagementModeResult(
        mode=2, management_id=None, mode_reason="user_opted_out"
    )


def test_mode_spans_organisations() -> None:
    orgs = {
        "acme": OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="verified",
        ),
        "beta": OrgMeta(
            org_id="beta",
            display_name="Beta",
            management_id="999988887777",
            management_status="verified",
        ),
    }
    out = resolve_management_mode(
        use_management=True,
        selected_account_ids=["444455556666", "555566667777"],
        org_by_id=orgs,
        account_to_org={"444455556666": "acme", "555566667777": "beta"},
    )
    assert out.mode == 2
    assert out.mode_reason == "spans_organisations"
    assert out.management_id is None


def test_mode_management_unverified() -> None:
    orgs = {
        "acme": OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="unverified",
        )
    }
    out = resolve_management_mode(
        use_management=True,
        selected_account_ids=["444455556666"],
        org_by_id=orgs,
        account_to_org={"444455556666": "acme"},
    )
    assert out.mode == 2
    assert out.mode_reason == "management_unverified"


def test_mode_verified_same_org() -> None:
    orgs = {
        "acme": OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="verified",
        )
    }
    out = resolve_management_mode(
        use_management=True,
        selected_account_ids=["444455556666", "555566667777"],
        org_by_id=orgs,
        account_to_org={"444455556666": "acme", "555566667777": "acme"},
    )
    assert out.mode == 1
    assert out.management_id == "111122223333"
    assert out.mode_reason is None


def test_sanitize_requested_by() -> None:
    assert sanitize_requested_by(None) == ""
    assert sanitize_requested_by("  Alice\x00Bob  ") == "AliceBob"
    assert len(sanitize_requested_by("x" * 100)) == 60
    with pytest.raises(ValueError):
        sanitize_requested_by("<script>")
