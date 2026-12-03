"""Phase 4 — readonly CFN template contract (TDD)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "05-readonly.yaml"


def _load_cfn(path: Path) -> dict:
    class CfnLoader(yaml.SafeLoader):
        pass

    def _construct(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node):
        if isinstance(node, yaml.ScalarNode):
            return {"Fn": tag_suffix, "Value": loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {"Fn": tag_suffix, "Value": loader.construct_sequence(node)}
        return {"Fn": tag_suffix, "Value": loader.construct_mapping(node)}

    CfnLoader.add_multi_constructor("!", _construct)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=CfnLoader)


def test_readonly_role_least_privilege_actions() -> None:
    doc = _load_cfn(TEMPLATE)
    assert "OperatorUser" in doc["Resources"]
    role = doc["Resources"]["ReadOnlyReviewRole"]
    assert role["Type"] == "AWS::IAM::Role"
    assert role["Properties"]["MaxSessionDuration"] == 3600
    policy = role["Properties"]["Policies"][0]["PolicyDocument"]
    actions: set[str] = set()
    for stmt in policy["Statement"]:
        acts = stmt["Action"]
        if isinstance(acts, str):
            actions.add(acts)
        else:
            actions.update(acts)
    for required in (
        "ce:Get*",
        "savingsplans:Describe*",
        "cost-optimization-hub:List*",
        "support:DescribeCases",
        "ec2:DescribeInstances",
        "ec2:DescribeVpcPeeringConnections",
        "ec2:DescribeTransitGatewayAttachments",
        "ec2:DescribeSecurityGroups",
        "ec2:DescribeVpcEndpoints",
        "ec2:DescribeNatGateways",
        "ec2:DescribeAddresses",
        "elasticloadbalancing:DescribeLoadBalancers",
        "ram:GetResourceShares",
        "ram:ListPrincipals",
        "iam:GetCredentialReport",
        "sts:GetCallerIdentity",
    ):
        assert required in actions
    # Phase 4: pin the network/RAM action list exactly (no wildcards for these).
    network_actions = {
        "ec2:DescribeVpcPeeringConnections",
        "ec2:DescribeTransitGatewayAttachments",
        "ec2:DescribeSecurityGroups",
        "ec2:DescribeVpcEndpoints",
        "ec2:DescribeNatGateways",
        "ec2:DescribeAddresses",
        "elasticloadbalancing:DescribeLoadBalancers",
        "ram:GetResourceShares",
        "ram:ListPrincipals",
    }
    assert network_actions <= actions
    assert not any(
        a.startswith("ec2:") and "*" in a for a in actions
    ), "keep ec2 actions explicit (no wildcards)"
    # Must not use AWS managed ReadOnlyAccess
    assert "ManagedPolicyArns" not in role["Properties"]
    assume_pol = doc["Resources"]["OperatorAssumePolicy"]["Properties"]["PolicyDocument"]
    assert assume_pol["Statement"][0]["Action"] == "sts:AssumeRole"
