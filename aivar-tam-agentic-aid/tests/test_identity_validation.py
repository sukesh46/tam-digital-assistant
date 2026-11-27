"""Phase 4 — Mode 1 Organizations validation layers (c)(d), mocked (TDD)."""

from __future__ import annotations

from botocore.exceptions import ClientError

import pytest

from agent.pipeline.identity import IdentityValidationError, validate_management_account


class _FakeOrgs:
    def __init__(self, *, describe=None, describe_exc=None, accounts=None, list_exc=None):
        self._describe = describe
        self._describe_exc = describe_exc
        self._accounts = accounts or []
        self._list_exc = list_exc

    def describe_organization(self):
        if self._describe_exc:
            raise self._describe_exc
        return {"Organization": self._describe}

    def get_paginator(self, name: str):
        assert name == "list_accounts"

        class _P:
            def __init__(self, outer):
                self.outer = outer

            def paginate(self):
                if self.outer._list_exc:
                    raise self.outer._list_exc
                yield {"Accounts": self.outer._accounts}

        return _P(self)


class _FakeSTS:
    def __init__(self, account: str):
        self.account = account

    def get_caller_identity(self):
        return {"Account": self.account, "Arn": f"arn:aws:iam::{self.account}:role/x"}


def _ce(code: str, message: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": message}}, "DescribeOrganization")


def test_mode1_ok_when_master_matches() -> None:
    orgs = _FakeOrgs(
        describe={"MasterAccountId": "111111111111"},
        accounts=[
            {"Id": "222222222222", "Status": "ACTIVE"},
            {"Id": "333333333333", "Status": "ACTIVE"},
        ],
    )
    out = validate_management_account(
        management_id="111111111111",
        member_ids=["222222222222", "333333333333"],
        sts_client=_FakeSTS("111111111111"),
        organizations_client=orgs,
    )
    assert out["ok"] is True
    assert out["master_account_id"] == "111111111111"


def test_mode1_rejects_when_entered_id_is_member() -> None:
    orgs = _FakeOrgs(describe={"MasterAccountId": "999999999999"})
    with pytest.raises(IdentityValidationError) as exc:
        validate_management_account(
            management_id="111111111111",
            member_ids=["222222222222"],
            sts_client=_FakeSTS("111111111111"),
            organizations_client=orgs,
        )
    assert "111111111111" in str(exc.value)
    assert "999999999999" in str(exc.value)
    assert "member account" in str(exc.value).lower()
    assert exc.value.code == "management_is_member"
    assert exc.value.suggested_management_id == "999999999999"


def test_mode1_rejects_standalone_orgs_not_in_use() -> None:
    orgs = _FakeOrgs(
        describe_exc=_ce("AWSOrganizationsNotInUseException", "not in use"),
    )
    with pytest.raises(IdentityValidationError) as exc:
        validate_management_account(
            management_id="111111111111",
            member_ids=["222222222222"],
            sts_client=_FakeSTS("111111111111"),
            organizations_client=orgs,
        )
    assert exc.value.code == "not_an_organization"
    assert "Mode 2" in str(exc.value) or "members only" in str(exc.value).lower()


def test_mode1_access_denied_is_role_config() -> None:
    orgs = _FakeOrgs(
        describe_exc=_ce("AccessDeniedException", "not authorized to organizations:DescribeOrganization"),
    )
    with pytest.raises(IdentityValidationError) as exc:
        validate_management_account(
            management_id="111111111111",
            member_ids=["222222222222"],
            sts_client=_FakeSTS("111111111111"),
            organizations_client=orgs,
        )
    assert exc.value.code == "organizations_access_denied"
    assert "organizations:DescribeOrganization" in str(exc.value)


def test_mode1_membership_missing_or_inactive() -> None:
    orgs = _FakeOrgs(
        describe={"MasterAccountId": "111111111111"},
        accounts=[
            {"Id": "222222222222", "Status": "ACTIVE"},
            {"Id": "333333333333", "Status": "SUSPENDED"},
        ],
    )
    with pytest.raises(IdentityValidationError) as exc:
        validate_management_account(
            management_id="111111111111",
            member_ids=["222222222222", "333333333333", "444444444444"],
            sts_client=_FakeSTS("111111111111"),
            organizations_client=orgs,
        )
    assert exc.value.code == "members_not_in_organization"
    assert "333333333333" in exc.value.offending_ids
    assert "444444444444" in exc.value.offending_ids


def test_sts_account_mismatch() -> None:
    orgs = _FakeOrgs(describe={"MasterAccountId": "111111111111"})
    with pytest.raises(IdentityValidationError) as exc:
        validate_management_account(
            management_id="111111111111",
            member_ids=["222222222222"],
            sts_client=_FakeSTS("000000000000"),
            organizations_client=orgs,
        )
    assert exc.value.code == "assume_role_account_mismatch"
