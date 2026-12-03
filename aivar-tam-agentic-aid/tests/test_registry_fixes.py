"""Post-phase-9 audit fixes: registry ETag, request cost, atomic writes, seed validation."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import pytest
from botocore.exceptions import ClientError

from backend.api import handler as api_handler
from backend.api.registry import (
    DynamoRegistryStore,
    FakeRegistryStore,
    OrgMeta,
    RegistryAccount,
)
from tests.test_registry_api import _event, _seed_store


class _SpyStore(FakeRegistryStore):
    def __init__(self) -> None:
        super().__init__()
        self.list_calls = 0

    def list_registry(self) -> dict[str, Any]:
        self.list_calls += 1
        return super().list_registry()


def _spy() -> _SpyStore:
    src = _seed_store()
    spy = _SpyStore()
    spy.orgs, spy.accounts = src.orgs, src.accounts
    spy.version, spy.updated_at = src.version, src.updated_at
    return spy


@pytest.mark.parametrize("header", ['"2"', 'W/"2"', '"1", "2"', "*"])
def test_registry_304_does_not_scan_the_table(header: str) -> None:
    spy = _spy()
    with patch("backend.api.handler.load_registry_store", return_value=spy):
        resp = api_handler.handler(_event("GET", "/api/registry", headers={"if-none-match": header}), None)
    assert resp["statusCode"] == 304
    assert spy.list_calls == 0, "ETag is the cheap version read; only a changed registry may be scanned"


def test_registry_200_when_etag_is_stale() -> None:
    spy = _spy()
    with patch("backend.api.handler.load_registry_store", return_value=spy):
        resp = api_handler.handler(_event("GET", "/api/registry", headers={"if-none-match": '"1"'}), None)
    assert resp["statusCode"] == 200 and spy.list_calls == 1


def test_job_polling_does_not_load_the_registry_or_portfolio() -> None:
    job = {"job_id": "j1", "tam_id": "tam-test-001", "status": "running", "heartbeat_at": "2999-01-01T00:00:00+00:00"}
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("registry/portfolio must not be read"))  # noqa: E731
    with (
        patch("backend.api.handler.load_registry_store", side_effect=boom),
        patch("backend.api.handler.get_caller", side_effect=boom),
        patch("backend.api.handler.get_job", return_value=job),
        patch("backend.api.handler.load_settings") as ls,
    ):
        ls.return_value.DEFAULT_TAM_ID = "tam-test-001"
        resp = api_handler.handler(_event("GET", "/api/jobs/j1"), None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["job_id"] == "j1"


# ------------------------------------------------------------ atomic writes ---
class _FakeDdbClient:
    def __init__(self, fail: str | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = fail

    def transact_write_items(self, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw)
        if self.fail == "conflict":
            raise ClientError(
                {"Error": {"Code": "TransactionCanceledException", "Message": "x"},
                 "CancellationReasons": [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}, {"Code": "None"}]},
                "TransactWriteItems",
            )
        if self.fail == "denied":
            raise ClientError({"Error": {"Code": "AccessDeniedException", "Message": "x"}}, "TransactWriteItems")
        return {}


def test_put_account_is_one_transaction_with_guard_item_and_version_bump() -> None:
    client = _FakeDdbClient()
    DynamoRegistryStore("registry-table", client=client).put_account(
        org_id="acme", account=RegistryAccount(account_id="444455556666", name="App")
    )
    (call,) = client.calls
    items = call["TransactItems"]
    assert len(items) == 3
    reverse, account, bump = items
    assert reverse["Put"]["ConditionExpression"].startswith("attribute_not_exists(pk)")
    assert reverse["Put"]["Item"]["pk"] == {"S": "ACCT#444455556666"}
    assert account["Put"]["Item"]["sk"] == {"S": "ACCT#444455556666"}
    assert "ADD" in bump["Update"]["UpdateExpression"]
    assert bump["Update"]["Key"]["pk"] == {"S": "REGISTRY"}


def test_put_account_conflict_means_other_organisation_and_writes_nothing() -> None:
    client = _FakeDdbClient(fail="conflict")
    with pytest.raises(ValueError, match="already belongs to another organisation"):
        DynamoRegistryStore("registry-table", client=client).put_account(
            org_id="acme", account=RegistryAccount(account_id="444455556666")
        )


def test_put_org_is_one_transaction_and_access_denied_surfaces() -> None:
    client = _FakeDdbClient()
    DynamoRegistryStore("registry-table", client=client).put_org(OrgMeta(org_id="acme", display_name="Acme"))
    assert len(client.calls[0]["TransactItems"]) == 2
    with pytest.raises(PermissionError):
        DynamoRegistryStore("registry-table", client=_FakeDdbClient(fail="denied")).put_org(
            OrgMeta(org_id="acme", display_name="Acme")
        )


# ------------------------------------------------------------- seed validation
def _desired(accounts_a: list[str], accounts_b: list[str] | None = None, **org_extra: Any) -> dict[str, Any]:
    orgs = [{"org_id": "acme", "display_name": "Acme", "accounts": [{"account_id": a} for a in accounts_a], **org_extra}]
    if accounts_b is not None:
        orgs.append({"org_id": "beta", "display_name": "Beta", "accounts": [{"account_id": a} for a in accounts_b]})
    return {"organisations": orgs}


def test_validation_collects_every_problem_before_any_write() -> None:
    from deploy.seed_registry import validate_desired

    errors = validate_desired(
        _desired(["12345", "444455556666"], ["444455556666"], management_id="abc", management_status="bogus"),
        current={"organisations": []},
    )
    text = " | ".join(errors)
    assert "12345" in text                       # not 12 digits
    assert "444455556666" in text and "more than one organisation" in text
    assert "management_id" in text and "management_status" in text


def test_validation_rejects_account_owned_by_another_registered_org() -> None:
    from deploy.seed_registry import validate_desired

    current = {"organisations": [{"org_id": "beta", "accounts": [{"account_id": "444455556666"}]}]}
    errors = validate_desired(_desired(["444455556666"]), current=current)
    assert any("already belongs to beta" in e for e in errors)


def test_verified_requires_explicit_acknowledgement_to_write(tmp_path, capsys) -> None:
    from deploy.seed_registry import main

    src = tmp_path / "r.json"
    src.write_text(json.dumps(_desired(["444455556666"], management_id="111122223333",
                                       management_status="verified")), encoding="utf-8")
    assert main([str(src), "--fake", "--yes"]) == 2          # refuses
    assert "--allow-verified" in capsys.readouterr().err
    assert main([str(src), "--fake", "--yes", "--allow-verified"]) == 0


def test_invalid_file_never_writes(tmp_path) -> None:
    from deploy.seed_registry import main

    src = tmp_path / "r.json"
    src.write_text(json.dumps(_desired(["not-an-account"])), encoding="utf-8")
    assert main([str(src), "--fake", "--yes"]) == 2


def test_removals_are_reported_as_not_applied(tmp_path, capsys) -> None:
    from deploy.seed_registry import main

    src = tmp_path / "r.json"
    src.write_text(json.dumps(_desired(["444455556666"])), encoding="utf-8")
    main([str(src), "--fake"])
    out = json.loads(capsys.readouterr().out)
    assert "removals_not_applied" in out
