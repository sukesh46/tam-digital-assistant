"""Pure posture extractors for the QBR (EC2/RDS/EKS/ElastiCache/network).

They read fields from describe responses the inventory collector ALREADY fetched
(field names pinned in ``contracts.py`` and checked against botocore), so posture
costs no extra API calls except the three small network describes.
"""

from __future__ import annotations

from typing import Any

# Ports whose exposure to the whole internet is a finding (admin + databases + caches).
ADMIN_DB_PORTS = frozenset(
    {22, 3389, 1433, 1521, 3306, 5432, 5439, 6379, 9200, 11211, 27017}
)
_OPEN_V4 = "0.0.0.0/0"
_OPEN_V6 = "::/0"


def ec2_posture(inst: dict[str, Any], *, account_id: str, region: str) -> dict[str, Any]:
    tokens = (inst.get("MetadataOptions") or {}).get("HttpTokens")
    return {
        "account_id": account_id,
        "region": region,
        "instance_id": str(inst.get("InstanceId") or ""),
        "instance_type": str(inst.get("InstanceType") or ""),
        "state": str((inst.get("State") or {}).get("Name") or ""),
        "architecture": str(inst.get("Architecture") or ""),
        # None = unknown (field absent); False = IMDSv1 still allowed.
        "imds_v2_required": None if tokens is None else tokens == "required",
        "public_ip": bool(inst.get("PublicIpAddress")),
        "az": str((inst.get("Placement") or {}).get("AvailabilityZone") or ""),
    }


def rds_instance_posture(db: dict[str, Any], *, account_id: str, region: str) -> dict[str, Any]:
    return {
        "account_id": account_id,
        "region": region,
        "resource_id": str(db.get("DBInstanceIdentifier") or ""),
        "kind": "instance",
        "engine": str(db.get("Engine") or ""),
        "engine_version": str(db.get("EngineVersion") or ""),
        "multi_az": bool(db.get("MultiAZ")),
        "backup_days": int(db.get("BackupRetentionPeriod") or 0),
        "encrypted": bool(db.get("StorageEncrypted")),
        "public": bool(db.get("PubliclyAccessible")),
        "cluster_id": str(db.get("DBClusterIdentifier") or ""),
        "members": 1,
    }


def rds_cluster_posture(c: dict[str, Any], *, account_id: str, region: str) -> dict[str, Any]:
    members = c.get("DBClusterMembers") or []
    return {
        "account_id": account_id,
        "region": region,
        "resource_id": str(c.get("DBClusterIdentifier") or ""),
        "kind": "cluster",
        "engine": str(c.get("Engine") or ""),
        "engine_version": str(c.get("EngineVersion") or ""),
        # An Aurora/DocumentDB cluster has failover only if it has a second member.
        "multi_az": bool(c.get("MultiAZ")) or len(members) > 1,
        "backup_days": int(c.get("BackupRetentionPeriod") or 0),
        "encrypted": bool(c.get("StorageEncrypted")),
        "public": False,
        "cluster_id": "",
        "members": len(members),
    }


def eks_posture(desc: dict[str, Any], *, account_id: str, region: str, name: str) -> dict[str, Any]:
    vpc = desc.get("resourcesVpcConfig") or {}
    cidrs = vpc.get("publicAccessCidrs") or []
    enabled_types = [
        t
        for entry in ((desc.get("logging") or {}).get("clusterLogging") or [])
        if entry.get("enabled")
        for t in (entry.get("types") or [])
    ]
    public = bool(vpc.get("endpointPublicAccess"))
    return {
        "account_id": account_id,
        "region": region,
        "name": name,
        "version": str(desc.get("version") or ""),
        "public_endpoint": public,
        "open_to_world": public and _OPEN_V4 in cidrs,
        "log_types_enabled": len(enabled_types),
        "support_type": str((desc.get("upgradePolicy") or {}).get("supportType") or ""),
    }


def cache_posture(c: dict[str, Any], *, account_id: str, region: str) -> dict[str, Any]:
    return {
        "account_id": account_id,
        "region": region,
        "cluster_id": str(c.get("CacheClusterId") or ""),
        "engine": str(c.get("Engine") or ""),
        "engine_version": str(c.get("EngineVersion") or ""),
        "replication_group": str(c.get("ReplicationGroupId") or ""),
        "az": str(c.get("PreferredAvailabilityZone") or ""),
        "node_type": str(c.get("CacheNodeType") or ""),
    }


def _matched_ports(perm: dict[str, Any]) -> list[str]:
    proto = str(perm.get("IpProtocol") or "")
    if proto == "-1":
        return ["all"]
    if proto not in {"tcp", "6"}:
        return []
    lo, hi = perm.get("FromPort"), perm.get("ToPort")
    if lo is None or hi is None:
        return []
    return [str(p) for p in sorted(ADMIN_DB_PORTS) if lo <= p <= hi]


def open_security_groups(
    groups: list[dict[str, Any]], *, account_id: str, region: str
) -> list[dict[str, Any]]:
    """Groups that allow the whole internet on admin/database ports (or everything)."""
    out: list[dict[str, Any]] = []
    for sg in groups:
        ports: set[str] = set()
        for perm in sg.get("IpPermissions") or []:
            world = any(r.get("CidrIp") == _OPEN_V4 for r in perm.get("IpRanges") or []) or any(
                r.get("CidrIpv6") == _OPEN_V6 for r in perm.get("Ipv6Ranges") or []
            )
            if world:
                ports.update(_matched_ports(perm))
        if ports:
            out.append(
                {
                    "account_id": account_id,
                    "region": region,
                    "sg_id": str(sg.get("GroupId") or ""),
                    "ports": sorted(ports, key=lambda p: (p == "all", int(p) if p.isdigit() else 0)),
                }
            )
    return out


def nat_gateway_rows(nats: list[dict[str, Any]], *, account_id: str, region: str) -> list[dict[str, Any]]:
    return [
        {
            "account_id": account_id,
            "region": region,
            "nat_id": str(n.get("NatGatewayId") or ""),
            "vpc_id": str(n.get("VpcId") or ""),
        }
        for n in nats
        if str(n.get("State") or "") == "available"
    ]


def idle_eip_rows(addresses: list[dict[str, Any]], *, account_id: str, region: str) -> list[dict[str, Any]]:
    """Elastic IPs with no association: they bill while idle."""
    return [
        {
            "account_id": account_id,
            "region": region,
            "allocation_id": str(a.get("AllocationId") or ""),
        }
        for a in addresses
        if not a.get("AssociationId")
    ]


def internet_facing_lb_rows(lbs: list[dict[str, Any]], *, account_id: str, region: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for lb in lbs:
        if str(lb.get("Scheme") or "") != "internet-facing":
            continue
        parts = str(lb.get("LoadBalancerArn") or "").split("/")
        out.append(
            {
                "account_id": account_id,
                "region": region,
                "lb_name": parts[2] if len(parts) >= 3 else "",
                "type": str(lb.get("Type") or ""),
            }
        )
    return out
