"""Inventory collector emits QBR posture records (offline fakes)."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from agent.pipeline.collectors.inventory import collect_inventory

A = "111111111111"


class _EC2:
    def __init__(self, deny_network: bool = False) -> None:
        self.deny_network = deny_network

    def can_paginate(self, _op: str) -> bool:
        return False

    def describe_regions(self, **_kw):
        return {"Regions": [{"RegionName": "us-east-1", "OptInStatus": "opt-in-not-required"}]}

    def describe_instances(self, **_kw):
        return {"Reservations": [{"Instances": [
            {"InstanceId": "i-1", "InstanceType": "m7g.large", "State": {"Name": "running"},
             "Architecture": "arm64", "MetadataOptions": {"HttpTokens": "required"},
             "Placement": {"AvailabilityZone": "us-east-1a"}},
            {"InstanceId": "i-2", "InstanceType": "m5.large", "State": {"Name": "running"},
             "Architecture": "x86_64", "MetadataOptions": {"HttpTokens": "optional"},
             "PublicIpAddress": "3.3.3.3", "Placement": {"AvailabilityZone": "us-east-1b"}},
        ]}]}

    def _net(self):
        if self.deny_network:
            raise ClientError({"Error": {"Code": "UnauthorizedOperation", "Message": "no"}}, "Describe")

    def describe_nat_gateways(self, **_kw):
        self._net()
        return {"NatGateways": [{"NatGatewayId": "n1", "State": "available", "VpcId": "vpc-1"}]}

    def describe_addresses(self, **_kw):
        return {"Addresses": [{"AllocationId": "eip-1"}, {"AllocationId": "eip-2", "AssociationId": "x"}]}

    def describe_security_groups(self, **_kw):
        return {"SecurityGroups": [{"GroupId": "sg-1", "IpPermissions": [
            {"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]}]}


class _ELB:
    def can_paginate(self, _op: str) -> bool:
        return False

    def describe_load_balancers(self, **_kw):
        return {"LoadBalancers": [{"Scheme": "internet-facing", "Type": "application",
                                   "LoadBalancerArn": "arn:aws:elasticloadbalancing:us-east-1:1:loadbalancer/app/web/1"}]}


class _RDS:
    def can_paginate(self, _op: str) -> bool:
        return False

    def describe_db_instances(self, **_kw):
        return {"DBInstances": [{"DBInstanceIdentifier": "db1", "DBInstanceClass": "db.t3", "Engine": "postgres",
                                 "EngineVersion": "14.9", "MultiAZ": False, "BackupRetentionPeriod": 7,
                                 "StorageEncrypted": True, "PubliclyAccessible": False}]}

    def describe_db_clusters(self, **_kw):
        return {"DBClusters": [{"DBClusterIdentifier": "aur", "Engine": "aurora-postgresql",
                                "DBClusterMembers": [{}, {}], "StorageEncrypted": True}]}


class _EKS:
    def can_paginate(self, _op: str) -> bool:
        return False

    def list_clusters(self, **_kw):
        return {"clusters": ["prod"]}

    def describe_cluster(self, **_kw):
        return {"cluster": {"version": "1.30", "arn": "arn:aws:eks:us-east-1:111111111111:cluster/prod",
                            "roleArn": "arn:aws:iam::111111111111:role/r",
                            "resourcesVpcConfig": {"endpointPublicAccess": True, "publicAccessCidrs": ["0.0.0.0/0"]},
                            "logging": {"clusterLogging": [{"enabled": False, "types": ["api"]}]}}}


class _Cache:
    def can_paginate(self, _op: str) -> bool:
        return False

    def describe_cache_clusters(self, **_kw):
        return {"CacheClusters": [{"CacheClusterId": "c1", "CacheNodeType": "cache.t3", "Engine": "redis",
                                   "EngineVersion": "7.0", "PreferredAvailabilityZone": "us-east-1a"}]}


class _Session:
    def __init__(self, deny_network: bool = False) -> None:
        self.deny_network = deny_network

    def client(self, service: str, **_kw: Any):
        return {"ec2": lambda: _EC2(self.deny_network), "elbv2": _ELB, "rds": _RDS,
                "eks": _EKS, "elasticache": _Cache}[service]()


def _run(deny_network: bool = False):
    return collect_inventory(
        session_factory=lambda _a: _Session(deny_network), account_ids=[A], home_region="us-east-1"
    )


def test_inventory_emits_posture_records_from_the_same_responses() -> None:
    result = _run()
    assert result.status == "ok"
    d = result.data
    assert d["posture_collected"] is True and d["network_collected"] is True
    assert [r["architecture"] for r in d["ec2_posture"]] == ["arm64", "x86_64"]
    assert [r["imds_v2_required"] for r in d["ec2_posture"]] == [True, False]
    kinds = {r["resource_id"]: r for r in d["rds_posture"]}
    assert kinds["db1"]["multi_az"] is False and kinds["aur"]["multi_az"] is True
    assert d["eks_posture"][0]["open_to_world"] is True and d["eks_posture"][0]["log_types_enabled"] == 0
    assert d["cache_posture"][0]["engine_version"] == "7.0"
    assert len(d["nat_rows"]) == 1 and [r["allocation_id"] for r in d["idle_eip_rows"]] == ["eip-1"]
    assert len(d["lb_rows"]) == 1 and d["open_sg_rows"][0]["ports"] == ["22"]
    # Existing row shapes are untouched (facts and tables still rely on them).
    assert d["ec2_rows"][0][:3] == [A, "us-east-1", "i-1"]


def test_roles_without_network_actions_still_get_inventory_and_say_so() -> None:
    result = _run(deny_network=True)
    assert result.status == "ok"
    d = result.data
    assert d["network_collected"] is False
    assert d["nat_rows"] == [] and len(d["ec2_posture"]) == 2
