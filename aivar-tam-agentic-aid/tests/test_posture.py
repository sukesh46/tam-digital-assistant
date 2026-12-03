"""Pure posture extractors (QBR Tier B)."""

from __future__ import annotations

from agent.pipeline.collectors import posture as P

A, R = "111111111111", "us-east-1"


def test_ec2_posture_reads_architecture_imds_public_ip_and_az() -> None:
    row = P.ec2_posture(
        {
            "InstanceId": "i-1", "InstanceType": "m7g.large", "State": {"Name": "running"},
            "Architecture": "arm64", "MetadataOptions": {"HttpTokens": "optional"},
            "PublicIpAddress": "1.2.3.4", "Placement": {"AvailabilityZone": "us-east-1a"},
        },
        account_id=A, region=R,
    )
    assert row["architecture"] == "arm64"
    assert row["imds_v2_required"] is False
    assert row["public_ip"] is True and row["az"] == "us-east-1a"


def test_ec2_imds_unknown_when_field_absent() -> None:
    row = P.ec2_posture({"InstanceId": "i-2"}, account_id=A, region=R)
    assert row["imds_v2_required"] is None and row["public_ip"] is False


def test_rds_instance_and_cluster_posture() -> None:
    inst = P.rds_instance_posture(
        {"DBInstanceIdentifier": "db1", "Engine": "postgres", "EngineVersion": "14.9", "MultiAZ": False,
         "BackupRetentionPeriod": 7, "StorageEncrypted": True, "PubliclyAccessible": True},
        account_id=A, region=R,
    )
    assert inst["engine_version"] == "14.9" and inst["public"] is True and inst["multi_az"] is False
    single = P.rds_cluster_posture({"DBClusterIdentifier": "c1", "DBClusterMembers": [{}]}, account_id=A, region=R)
    pair = P.rds_cluster_posture({"DBClusterIdentifier": "c2", "DBClusterMembers": [{}, {}]}, account_id=A, region=R)
    assert single["multi_az"] is False and single["members"] == 1  # "1 instance" = no failover target
    assert pair["multi_az"] is True


def test_eks_posture() -> None:
    row = P.eks_posture(
        {"version": "1.30", "resourcesVpcConfig": {"endpointPublicAccess": True, "publicAccessCidrs": ["0.0.0.0/0"]},
         "logging": {"clusterLogging": [{"enabled": True, "types": ["api", "audit"]}, {"enabled": False, "types": ["scheduler"]}]},
         "upgradePolicy": {"supportType": "EXTENDED"}},
        account_id=A, region=R, name="prod",
    )
    assert row["public_endpoint"] and row["open_to_world"]
    assert row["log_types_enabled"] == 2 and row["support_type"] == "EXTENDED"
    private = P.eks_posture({"resourcesVpcConfig": {"endpointPublicAccess": False, "publicAccessCidrs": ["0.0.0.0/0"]}},
                            account_id=A, region=R, name="p")
    assert private["open_to_world"] is False  # a private endpoint is not exposed


def test_open_security_groups_only_flag_admin_and_database_ports() -> None:
    groups = [
        {"GroupId": "sg-ssh", "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22,
                                                  "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]},
        {"GroupId": "sg-web", "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443,
                                                  "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]},
        {"GroupId": "sg-all", "IpPermissions": [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]},
        {"GroupId": "sg-internal", "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22,
                                                       "IpRanges": [{"CidrIp": "10.0.0.0/8"}]}]},
        {"GroupId": "sg-v6", "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 3000, "ToPort": 6000,
                                                 "Ipv6Ranges": [{"CidrIpv6": "::/0"}]}]},
    ]
    out = {g["sg_id"]: g["ports"] for g in P.open_security_groups(groups, account_id=A, region=R)}
    assert out == {"sg-ssh": ["22"], "sg-all": ["all"], "sg-v6": ["3306", "3389", "5432", "5439"]}


def test_network_rows() -> None:
    assert len(P.nat_gateway_rows([{"NatGatewayId": "n1", "State": "available"},
                                   {"NatGatewayId": "n2", "State": "deleted"}], account_id=A, region=R)) == 1
    assert [r["allocation_id"] for r in P.idle_eip_rows(
        [{"AllocationId": "e1"}, {"AllocationId": "e2", "AssociationId": "a"}], account_id=A, region=R)] == ["e1"]
    assert len(P.internet_facing_lb_rows([{"Scheme": "internal"}, {"Scheme": "internet-facing", "Type": "application",
                                           "LoadBalancerArn": "arn:aws:elasticloadbalancing:us-east-1:1:loadbalancer/app/x/1"}],
                                          account_id=A, region=R)) == 1
