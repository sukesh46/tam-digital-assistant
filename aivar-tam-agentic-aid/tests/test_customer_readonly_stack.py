"""Phase 5 — customer readonly CFN template contract (TDD)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "20-customer-readonly.yaml"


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


def test_customer_readonly_defaults_and_params() -> None:
    doc = _load_cfn(TEMPLATE)
    params = doc["Parameters"]
    assert params["RoleName"]["Default"] == "AivarTAM-ReadOnly-Review"
    assert "AgentAccountId" in params
    assert "ExternalId" in params
    assert params["ExternalId"].get("NoEcho") is True
    # ExternalId is a switch: empty while testing, set when the app turns it on.
    assert params["ExternalId"]["Default"] == ""


def test_customer_readonly_least_privilege_and_external_id_trust() -> None:
    doc = _load_cfn(TEMPLATE)
    role = doc["Resources"]["ReadOnlyReviewRole"]
    assert role["Type"] == "AWS::IAM::Role"
    assert role["Properties"]["MaxSessionDuration"] == 3600
    assert "ManagedPolicyArns" not in role["Properties"]

    trust = role["Properties"]["AssumeRolePolicyDocument"]
    stmt = trust["Statement"][0]
    assert stmt["Action"] == "sts:AssumeRole"
    cond = stmt["Condition"]
    assert cond["Fn"] == "If" and cond["Value"][0] == "RequireExternalId"
    assert "sts:ExternalId" in cond["Value"][1]["StringEquals"]
    assert cond["Value"][2] == {"Fn": "Ref", "Value": "AWS::NoValue"}

    policy = role["Properties"]["Policies"][0]["PolicyDocument"]
    actions: set[str] = set()
    for s in policy["Statement"]:
        acts = s["Action"]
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
        "organizations:ListAccounts",
        "organizations:DescribeOrganization",
    ):
        assert required in actions
    # Never called by the collectors, so never granted.
    assert "support:DescribeSeverityLevels" not in actions
    assert "sts:GetCallerIdentity" not in actions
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
    assert not any(a.startswith("ec2:") and "*" in a for a in actions)
