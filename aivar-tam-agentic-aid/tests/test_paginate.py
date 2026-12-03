"""Phase 1 — aws_calls.paginate Stubber coverage (offline)."""

from __future__ import annotations

import boto3
import pytest
from botocore.stub import Stubber

from agent.pipeline.collectors.aws_calls import default_page_size, paginate


def test_ec2_page_size_assumption_pinned() -> None:
    # ASSUMPTION: DescribeInstances MaxResults up to 1000.
    assert default_page_size("ec2", "describe_instances") == 1000


def test_paginate_single_page_rds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLLECT_MAX_PAGES", "100")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)

    client = boto3.client("rds", region_name="us-east-1")
    stubber = Stubber(client)
    stubber.add_response(
        "describe_db_instances",
        {
            "DBInstances": [
                {"DBInstanceIdentifier": "db-1", "DBInstanceClass": "db.t3.micro"}
            ]
        },
        {"MaxRecords": 100},
    )
    with stubber:
        result = paginate(client, "describe_db_instances", result_key="DBInstances")
    assert len(result.items) == 1
    assert result.pages == 1
    assert result.truncated is False
    stubber.assert_no_pending_responses()


def test_paginate_three_pages_eks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLLECT_MAX_PAGES", "100")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)

    client = boto3.client("eks", region_name="us-east-1")
    stubber = Stubber(client)
    stubber.add_response(
        "list_clusters",
        {"clusters": ["a"], "nextToken": "t1"},
        {"maxResults": 100},
    )
    stubber.add_response(
        "list_clusters",
        {"clusters": ["b"], "nextToken": "t2"},
        {"maxResults": 100, "nextToken": "t1"},
    )
    stubber.add_response(
        "list_clusters",
        {"clusters": ["c"]},
        {"maxResults": 100, "nextToken": "t2"},
    )
    with stubber:
        result = paginate(client, "list_clusters", result_key="clusters")
    assert result.items == ["a", "b", "c"]
    assert result.pages == 3
    assert result.truncated is False


def test_paginate_empty_page_with_token_ec2(monkeypatch: pytest.MonkeyPatch) -> None:
    """EC2 docs: empty page can still return NextToken — must keep looping."""
    monkeypatch.setenv("COLLECT_MAX_PAGES", "100")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)

    client = boto3.client("ec2", region_name="us-east-1")
    stubber = Stubber(client)
    stubber.add_response(
        "describe_instances",
        {"Reservations": [], "NextToken": "cont"},
        {"MaxResults": 1000},
    )
    stubber.add_response(
        "describe_instances",
        {
            "Reservations": [
                {
                    "Instances": [
                        {
                            "InstanceId": "i-1",
                            "InstanceType": "t3.micro",
                            "State": {"Name": "running"},
                        }
                    ]
                }
            ]
        },
        {"MaxResults": 1000, "NextToken": "cont"},
    )
    with stubber:
        result = paginate(client, "describe_instances", result_key="Reservations")
    assert len(result.items) == 1
    assert result.pages == 2


def test_paginate_truncated_when_max_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLLECT_MAX_PAGES", "2")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)

    client = boto3.client("eks", region_name="us-east-1")
    stubber = Stubber(client)
    stubber.add_response(
        "list_clusters",
        {"clusters": ["a"], "nextToken": "t1"},
        {"maxResults": 100},
    )
    stubber.add_response(
        "list_clusters",
        {"clusters": ["b"], "nextToken": "t2"},
        {"maxResults": 100, "nextToken": "t1"},
    )
    with stubber:
        result = paginate(client, "list_clusters", result_key="clusters")
    assert result.items == ["a", "b"]
    assert result.pages == 2
    assert result.truncated is True


def test_paginate_rejects_ec2_maxresults_with_instance_ids() -> None:
    client = boto3.client("ec2", region_name="us-east-1")
    with pytest.raises(ValueError, match="InstanceIds"):
        paginate(
            client,
            "describe_instances",
            result_key="Reservations",
            InstanceIds=["i-1"],
            page_size=100,
        )


def test_manual_paginate_savings_plans_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLLECT_MAX_PAGES", "100")
    import importlib
    import config.settings as settings_mod

    importlib.reload(settings_mod)

    client = boto3.client("ce", region_name="us-east-1")
    stubber = Stubber(client)
    period = {"Start": "2026-01-01", "End": "2026-02-01"}
    stubber.add_response(
        "get_savings_plans_coverage",
        {
            "SavingsPlansCoverages": [
                {
                    "TimePeriod": period,
                    "Coverage": {
                        "CoveragePercentage": "80",
                        "OnDemandCost": "1",
                        "SpendCoveredBySavingsPlans": "1",
                        "TotalCost": "2",
                    },
                }
            ],
            "NextToken": "n1",
        },
        {"TimePeriod": period, "Granularity": "MONTHLY"},
    )
    stubber.add_response(
        "get_savings_plans_coverage",
        {
            "SavingsPlansCoverages": [
                {
                    "TimePeriod": {"Start": "2026-02-01", "End": "2026-03-01"},
                    "Coverage": {
                        "CoveragePercentage": "90",
                        "OnDemandCost": "1",
                        "SpendCoveredBySavingsPlans": "1",
                        "TotalCost": "2",
                    },
                }
            ]
        },
        {"TimePeriod": period, "Granularity": "MONTHLY", "NextToken": "n1"},
    )
    with stubber:
        result = paginate(
            client,
            "get_savings_plans_coverage",
            result_key="SavingsPlansCoverages",
            TimePeriod=period,
            Granularity="MONTHLY",
        )
    assert len(result.items) == 2
    assert result.pages == 2
