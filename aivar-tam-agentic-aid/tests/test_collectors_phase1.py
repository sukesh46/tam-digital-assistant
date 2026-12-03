"""Phase 1 — collector Stubber / fake-client fixes (D1, D5, D9–D11)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import boto3
from botocore.exceptions import ClientError
from botocore.stub import Stubber

from agent.pipeline.collectors.commitments import collect_commitments
from agent.pipeline.collectors.cost_opt_hub import collect_optimization
from agent.pipeline.collectors.iam_security import collect_security
from agent.pipeline.collectors.support_cases import collect_support
from agent.pipeline.collectors.trusted_advisor import collect_trusted_advisor


def test_commitments_reads_savings_plans_coverages() -> None:
    """D1: SP coverage/util keys must match botocore, not CoveragesByTime."""

    class FakeCE:
        def get_savings_plans_coverage(self, **kwargs):  # noqa: ANN003
            assert "NextPageToken" not in kwargs
            return {
                "SavingsPlansCoverages": [
                    {
                        "TimePeriod": {"Start": "2026-01-01", "End": "2026-02-01"},
                        "Coverage": {"CoveragePercentage": "75.5"},
                    }
                ]
            }

        def get_savings_plans_utilization(self, **_kwargs):  # noqa: ANN003
            return {
                "SavingsPlansUtilizationsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-01-01", "End": "2026-02-01"},
                        "Utilization": {"UtilizationPercentage": "88.0"},
                    }
                ],
                "Total": {"Utilization": {"UtilizationPercentage": "88.0"}},
            }

        def get_reservation_utilization(self, **_kwargs):  # noqa: ANN003
            return {
                "UtilizationsByTime": [
                    {
                        "TimePeriod": {"Start": "2026-01-01", "End": "2026-02-01"},
                        "Total": {"UtilizationPercentage": "91.0"},
                    }
                ]
            }

        def can_paginate(self, _op: str) -> bool:
            return False

    class FakeSP:
        def describe_savings_plans(self, **_kwargs):  # noqa: ANN003
            return {"savingsPlans": [{"savingsPlanId": "sp-1"}]}

        def can_paginate(self, _op: str) -> bool:
            return False

    result = collect_commitments(
        ce_client_factory=lambda: FakeCE(),
        sp_client_factory=lambda: FakeSP(),
        start=date(2026, 1, 1),
        end=date(2026, 2, 1),
    )
    assert result.status == "ok"
    assert result.data is not None
    assert result.data["series"]["SP coverage %"] == [75.5]
    assert result.data["series"]["SP utilization %"] == [88.0]
    assert result.data["series"]["RI utilization %"] == [91.0]


def test_support_include_communications_false_and_account_id() -> None:
    client = boto3.client("support", region_name="us-east-1")
    stubber = Stubber(client)
    after = datetime(2026, 1, 1, tzinfo=timezone.utc)
    after_s = "2026-01-01T00:00:00Z"
    stubber.add_response(
        "describe_cases",
        {"cases": [{"caseId": "case-1", "subject": "help"}]},
        {
            "includeResolvedCases": True,
            "includeCommunications": False,
            "afterTime": after_s,
            "maxResults": 100,
        },
    )
    with stubber:
        result = collect_support(
            client_factory=lambda _aid: client,
            account_ids=["111122223333"],
            after=after,
        )
    assert result.status == "ok"
    assert result.data is not None
    assert len(result.data["cases"]) == 1
    assert result.data["cases"][0]["account_id"] == "111122223333"
    stubber.assert_no_pending_responses()


def test_coh_keeps_fields_and_dedupes() -> None:
    class FakeCOH:
        def list_recommendations(self, **kwargs):  # noqa: ANN003
            assert kwargs.get("includeAllRecommendations") is False
            return {
                "items": [
                    {
                        "recommendationId": "r1",
                        "accountId": "111122223333",
                        "region": "us-east-1",
                        "resourceId": "i-1",
                        "currentResourceType": "Ec2Instance",
                        "recommendedResourceType": "Ec2Instance",
                        "estimatedMonthlySavings": 10.0,
                        "estimatedSavingsPercentage": 20.0,
                        "actionType": "Rightsize",
                        "implementationEffort": "Low",
                        "currencyCode": "USD",
                    },
                    {
                        "recommendationId": "r1",
                        "accountId": "111122223333",
                        "region": "us-east-1",
                        "resourceId": "i-1",
                        "currentResourceType": "Ec2Instance",
                        "recommendedResourceType": "Ec2Instance",
                        "estimatedMonthlySavings": 10.0,
                        "estimatedSavingsPercentage": 20.0,
                        "actionType": "Rightsize",
                        "implementationEffort": "Low",
                        "currencyCode": "USD",
                    },
                    {
                        "recommendationId": "r2",
                        "accountId": "111122223333",
                        "region": "us-west-2",
                        "resourceId": "i-2",
                        "currentResourceType": "Ec2Instance",
                        "recommendedResourceType": "Ec2Instance",
                        "estimatedMonthlySavings": 5.0,
                        "estimatedSavingsPercentage": 10.0,
                        "actionType": "Stop",
                        "implementationEffort": "VeryLow",
                        "currencyCode": "USD",
                    },
                ]
            }

        def can_paginate(self, _op: str) -> bool:
            return False

    result = collect_optimization(client_factory=lambda: FakeCOH())
    assert result.status == "ok"
    assert result.data is not None
    assert len(result.data["recommendations"]) == 2
    assert result.data["total_monthly_savings_usd"] == 15.0
    row = result.data["recommendations"][0]
    assert row["accountId"] == "111122223333"
    assert row["region"] == "us-east-1"
    assert row["resourceId"] == "i-1"
    assert "[:12]" not in str(result.data.get("top_raw"))
    assert len(result.data["top_raw"]) == 2


def test_trusted_advisor_fallback_marks_definitions_only() -> None:
    class BoomTA:
        def list_recommendations(self, **_kwargs):  # noqa: ANN003
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "no"}},
                "ListRecommendations",
            )

        def can_paginate(self, _op: str) -> bool:
            return False

    class FakeSupport:
        def describe_trusted_advisor_checks(self, **_kwargs):  # noqa: ANN003
            return {"checks": [{"id": "check-1", "name": "MFA"}]}

    result = collect_trusted_advisor(
        ta_client_factory=lambda _a: BoomTA(),
        support_client_factory=lambda _a: FakeSupport(),
        account_ids=["111122223333"],
    )
    assert result.status == "ok"
    assert result.data is not None
    assert result.data["definitions_only"] is True
    assert result.data["items"][0]["account_id"] == "111122223333"


def test_trusted_advisor_throttle_is_not_masked_by_definitions_fallback() -> None:
    class ThrottledTA:
        def list_recommendations(self, **_kwargs):  # noqa: ANN003
            raise ClientError(
                {"Error": {"Code": "ThrottlingException", "Message": "slow down"}},
                "ListRecommendations",
            )

        def can_paginate(self, _op: str) -> bool:
            return False

    class FakeSupport:
        def describe_trusted_advisor_checks(self, **_kwargs):  # noqa: ANN003
            raise AssertionError("fallback must not run for a throttled primary call")

    result = collect_trusted_advisor(
        ta_client_factory=lambda _a: ThrottledTA(),
        support_client_factory=lambda _a: FakeSupport(),
        account_ids=["111122223333"],
    )
    assert result.status == "error"
    assert result.per_account == {"111122223333": "error"}


def test_iam_credential_report_backoff_and_all_users() -> None:
    sleeps: list[float] = []

    class FakeIAM:
        def __init__(self) -> None:
            self._gets = 0

        def generate_credential_report(self):
            return {"State": "STARTED"}

        def get_account_summary(self):
            return {"SummaryMap": {"AccountMFAEnabled": 1, "Users": 2}}

        def get_account_password_policy(self):
            return {"PasswordPolicy": {}}

        def get_credential_report(self):
            self._gets += 1
            if self._gets < 3:
                raise ClientError(
                    {"Error": {"Code": "ReportInProgress", "Message": "wait"}},
                    "GetCredentialReport",
                )
            csv = (
                "user,arn,user_creation_time,password_enabled,password_last_used,"
                "password_last_changed,password_next_rotation,mfa_active,"
                "access_key_1_active,access_key_1_last_rotated,"
                "access_key_2_active,access_key_2_last_rotated\n"
                "<root_account>,arn,2020-01-01T00:00:00+00:00,false,N/A,N/A,N/A,true,"
                "false,N/A,false,N/A\n"
                "alice,arn,2021-01-01T00:00:00+00:00,true,2026-01-01T00:00:00+00:00,"
                "2021-01-01T00:00:00+00:00,N/A,false,true,2020-01-01T00:00:00+00:00,"
                "false,N/A\n"
            )
            return {"Content": csv.encode("utf-8")}

    result = collect_security(
        client_factory=lambda _a: FakeIAM(),
        account_ids=["111122223333"],
        sleep_fn=sleeps.append,
        deadline_seconds=10,
    )
    assert result.status == "ok"
    assert result.data is not None
    assert len(sleeps) == 2
    assert result.data["rows"][0][2] == "false"  # root keys
    users = {u["user"]: u for u in result.data["users"]}
    assert "<root_account>" in users
    assert users["alice"]["mfa_active"] == "false"
    assert len(result.data["rows"]) == 1  # no [:12] truncation of empty extras


def test_iam_report_timeout_is_flagged_not_reported_as_known() -> None:
    class StuckIAM:
        def generate_credential_report(self):
            return {"State": "STARTED"}

        def get_account_summary(self):
            return {"SummaryMap": {"AccountMFAEnabled": 1, "Users": 2}}

        def get_account_password_policy(self):
            return {"PasswordPolicy": {}}

        def get_credential_report(self):
            raise ClientError(
                {"Error": {"Code": "ReportInProgress", "Message": "wait"}},
                "GetCredentialReport",
            )

    result = collect_security(
        client_factory=lambda _a: StuckIAM(),
        account_ids=["111122223333"],
        sleep_fn=lambda _s: None,
        deadline_seconds=1,
    )
    assert result.data is not None
    # Root access-key status is genuinely unknown and the account says why.
    assert result.data["rows"][0][2] == "unknown"
    assert result.data["report_pending_accounts"] == ["111122223333"]


def test_collectors_have_no_silent_twelve_cap() -> None:
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "agent" / "pipeline" / "collectors"
    offenders = []
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "[:12]" in text:
            offenders.append(path.name)
    assert offenders == [], f"silent [:12] still in collectors: {offenders}"
