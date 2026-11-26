"""Phase 2 — base CloudFormation template contract (TDD)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "00-base.yaml"


def _load_cfn(path: Path) -> dict:
    """Parse CFN YAML, treating intrinsic tags (!Ref, !Sub, …) as plain strings."""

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


def test_base_template_exists() -> None:
    assert TEMPLATE.is_file()


def test_base_template_has_ecr_and_artifacts_bucket() -> None:
    doc = _load_cfn(TEMPLATE)
    assert doc["AWSTemplateFormatVersion"] == "2010-09-09"
    resources = doc["Resources"]
    assert "EcrRepository" in resources
    assert resources["EcrRepository"]["Type"] == "AWS::ECR::Repository"
    assert "ArtifactsBucket" in resources
    assert resources["ArtifactsBucket"]["Type"] == "AWS::S3::Bucket"
    ecr = resources["EcrRepository"]["Properties"]
    assert ecr["ImageScanningConfiguration"]["ScanOnPush"] is True
    assert "LifecyclePolicy" in ecr
    bucket = resources["ArtifactsBucket"]["Properties"]
    assert bucket["PublicAccessBlockConfiguration"]["BlockPublicAcls"] is True
    assert bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"]


def test_base_template_outputs_and_tags() -> None:
    doc = _load_cfn(TEMPLATE)
    outs = doc["Outputs"]
    assert "EcrRepositoryUri" in outs
    assert "ArtifactsBucketName" in outs
    tags = {
        t["Key"]: t["Value"]
        for t in doc["Resources"]["EcrRepository"]["Properties"]["Tags"]
    }
    assert tags["Project"] == "aivar-tam-aid"
    assert tags["Environment"] == "test"
    assert tags["Managed-By"] == "cloudformation"
    assert tags["Owner"]["Fn"] in {"Ref", "!Ref"} or "OwnerTag" in str(tags["Owner"])
    assert doc["Parameters"]["OwnerTag"]["Default"] == "Sukesh"


def test_base_template_parameters_include_prefix() -> None:
    doc = _load_cfn(TEMPLATE)
    assert "PrefixName" in doc["Parameters"]
