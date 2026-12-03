"""Phase 4 — cross_account / network / RAM / orgs Stubber tests (offline)."""

from __future__ import annotations

import boto3
from botocore.stub import Stubber

from agent.pipeline.collectors.cross_account import (
    classify_arn_refs,
    collect_cross_account,
    list_org_accounts,
    sample_policy_targets,
)


def test_list_org_accounts_pages_including_empty_token_page() -> None:
    client = boto3.client("organizations", region_name="us-east-1")
    stubber = Stubber(client)
    stubber.add_response(
        "list_accounts",
        {
            "Accounts": [{"Id": "111122223333", "Name": "A", "Status": "ACTIVE"}],
            "NextToken": "t1",
        },
        {"MaxResults": 20},
    )
    stubber.add_response(
        "list_accounts",
        {"Accounts": [], "NextToken": "t2"},  # empty page with token
        {"MaxResults": 20, "NextToken": "t1"},
    )
    stubber.add_response(
        "list_accounts",
        {"Accounts": [{"Id": "999988887777", "Name": "B", "Status": "ACTIVE"}]},
        {"MaxResults": 20, "NextToken": "t2"},
    )
    with stubber:
        ids = list_org_accounts(client)
    assert ids == ["111122223333", "999988887777"]
    stubber.assert_no_pending_responses()


def test_sample_policy_targets_off_by_default() -> None:
    arns = [f"arn:aws:s3:::bucket-{i}" for i in range(10)]
    assert sample_policy_targets(arns, cap=0) == []
    sampled = sample_policy_targets(arns, cap=3)
    assert len(sampled) == 3
    # Deterministic
    assert sample_policy_targets(arns, cap=3) == sampled


def test_network_and_ram_stubber_collect(monkeypatch) -> None:  # noqa: ANN001
    account = "111122223333"
    session = boto3.Session(region_name="us-east-1")
    ec2 = session.client("ec2", region_name="us-east-1")
    ram = session.client("ram", region_name="us-east-1")
    orgs = session.client("organizations", region_name="us-east-1")

    ec2_stub = Stubber(ec2)
    ram_stub = Stubber(ram)
    orgs_stub = Stubber(orgs)

    # regions.describe_regions is called via enabled_regions — monkeypatch it.
    monkeypatch.setattr(
        "agent.pipeline.collectors.cross_account.enabled_regions",
        lambda *_a, **_k: ["us-east-1"],
    )

    def fake_make_client(sess, service, region_name=None):  # noqa: ANN001
        if service == "ec2":
            return ec2
        if service == "ram":
            return ram
        if service == "organizations":
            return orgs
        raise AssertionError(service)

    monkeypatch.setattr(
        "agent.pipeline.collectors.cross_account.make_client", fake_make_client
    )

    ec2_stub.add_response(
        "describe_vpc_peering_connections",
        {
            "VpcPeeringConnections": [
                {
                    "VpcPeeringConnectionId": "pcx-1",
                    "RequesterVpcInfo": {"OwnerId": account},
                    "AccepterVpcInfo": {"OwnerId": "999988887777"},
                }
            ]
        },
        {},
    )
    ec2_stub.add_response(
        "describe_transit_gateway_attachments",
        {
            "TransitGatewayAttachments": [
                {
                    "TransitGatewayAttachmentId": "tgw-attach-1",
                    "ResourceOwnerId": "555566667777",
                    "TransitGatewayOwnerId": account,
                }
            ]
        },
        {},
    )
    ec2_stub.add_response(
        "describe_security_groups",
        {
            "SecurityGroups": [
                {
                    "GroupId": "sg-1",
                    "IpPermissions": [
                        {
                            "UserIdGroupPairs": [
                                {"UserId": "444455556666", "GroupId": "sg-peer"}
                            ]
                        }
                    ],
                }
            ]
        },
        {},
    )
    ec2_stub.add_response(
        "describe_vpc_endpoints",
        {
            "VpcEndpoints": [
                {"VpcEndpointId": "vpce-1", "OwnerId": account},
                {"VpcEndpointId": "vpce-2", "OwnerId": "222233334444"},
            ]
        },
        {},
    )
    ram_stub.add_response(
        "get_resource_shares",
        {
            "resourceShares": [
                {
                    "resourceShareArn": "arn:aws:ram:us-east-1:888877776666:resource-share/x",
                    "owningAccountId": "888877776666",
                }
            ]
        },
        {"resourceOwner": "OTHER-ACCOUNTS"},
    )
    ram_stub.add_response(
        "list_principals",
        {"principals": [{"id": "777766665555", "resourceShareArn": "arn:aws:ram:..."}]},
        {"resourceOwner": "OTHER-ACCOUNTS"},
    )
    orgs_stub.add_response(
        "list_accounts",
        {
            "Accounts": [
                {"Id": account, "Status": "ACTIVE"},
                {"Id": "999988887777", "Status": "ACTIVE"},
            ]
        },
        {"MaxResults": 20},
    )

    with ec2_stub, ram_stub, orgs_stub:
        result = collect_cross_account(
            session_factory=lambda _a: session,
            account_ids=[account],
            home_region="us-east-1",
            selected_accounts=[account],
            org_account_ids=None,
            try_list_org_accounts=True,
        )

    assert result.status == "ok"
    assert result.data is not None
    refs = result.data["refs"]
    dsts = {r["dst_account"] for r in refs}
    assert "999988887777" in dsts  # peering accepter
    assert "555566667777" in dsts  # tgw resource owner
    assert "444455556666" in dsts  # sg pair
    assert "222233334444" in dsts  # vpce owner
    assert "888877776666" in dsts  # ram share
    assert "777766665555" in dsts  # ram principal
    # Peering to org member not selected → same_org_out_of_scope
    peer = next(r for r in refs if r["dst_account"] == "999988887777")
    assert peer["kind"] == "same_org_out_of_scope"
    # Self owner on vpce-1 must not appear
    assert account not in dsts or all(
        r["dst_account"] != account for r in refs
    )


def test_classify_arn_refs_from_inventory_harvest() -> None:
    refs = classify_arn_refs(
        [
            {
                "src_resource": "db-1",
                "dst_account": "999988887777",
                "via": "rds_cluster_arn",
                "s3_key": "",
                "json_pointer": "/DBClusters/0/DBClusterArn",
            }
        ],
        scanned_account="111122223333",
        selected_accounts=["111122223333"],
        org_account_ids=None,
    )
    assert len(refs) == 1
    assert refs[0]["kind"] == "unknown"
    assert refs[0]["via"] == "rds_cluster_arn"
