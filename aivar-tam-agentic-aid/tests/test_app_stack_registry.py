"""Phase 7 — app stack registry table + IAM + route contracts."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "10-app.yaml"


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


def test_registry_table_pk_sk() -> None:
    doc = _load_cfn(TEMPLATE)
    props = doc["Resources"]["RegistryTable"]["Properties"]
    keys = {k["AttributeName"]: k["KeyType"] for k in props["KeySchema"]}
    assert keys == {"pk": "HASH", "sk": "RANGE"}


def test_api_role_registry_actions() -> None:
    doc = _load_cfn(TEMPLATE)
    stmts = doc["Resources"]["ApiRole"]["Properties"]["Policies"][0]["PolicyDocument"][
        "Statement"
    ]
    registry = next(s for s in stmts if s.get("Sid") == "RegistryRead")
    assert set(registry["Action"]) >= {
        "dynamodb:GetItem",
        "dynamodb:Query",
        "dynamodb:Scan",
    }
    portfolios = next(s for s in stmts if s.get("Sid") == "PortfoliosRead")
    assert "dynamodb:Query" in portfolios["Action"]


def test_registry_route_and_env() -> None:
    doc = _load_cfn(TEMPLATE)
    routes = {
        doc["Resources"][k]["Properties"]["RouteKey"]
        for k in doc["Resources"]
        if k.startswith("Route")
    }
    assert "GET /api/registry" in routes
    env = doc["Resources"]["ApiFunction"]["Properties"]["Environment"]["Variables"]
    assert "REGISTRY_TABLE" in env
    assert env.get("CROSS_ACCOUNT_MODE") == {"Fn": "Ref", "Value": "CrossAccountMode"}
    doc_params = doc["Parameters"]
    assert doc_params["CrossAccountMode"]["Default"] == "off"
    assert doc_params["CrossAccountMode"]["AllowedValues"] == ["off", "external_id"]
    assert doc_params["ReadonlyRoleName"]["Default"] == "AivarTAM-ReadOnly-Review"
    assert "RegistryTableName" in doc["Outputs"]


def test_registry_table_is_protected_from_stack_delete_and_has_pitr() -> None:
    res = _load_cfn(TEMPLATE)["Resources"]["RegistryTable"]
    assert res["DeletionPolicy"] == "Retain" and res["UpdateReplacePolicy"] == "Retain"
    assert res["Properties"]["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True
