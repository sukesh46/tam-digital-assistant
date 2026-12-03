"""Declarative AWS API contracts used by collectors and guarded by tests.

Collectors MUST import field / token names from here so `tests/test_api_contracts.py`
asserts against the same identifiers the runtime code uses (not a stale copy).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ApiCallContract:
    """One AWS operation we call, and the shapes we depend on."""

    id: str
    service: str
    operation: str  # PascalCase as in botocore
    request_params: frozenset[str]
    # Dotted paths from the output shape root (list members use [] for the member).
    response_paths: tuple[str, ...]
    token_in: str | None
    token_out: str | None
    result_key: str | None


# ---- Cost Explorer: Savings Plans / RI ---------------------------------------
# Verified against botocore ce model (GetSavingsPlansCoverage output members).
CE_SP_COVERAGE_RESULT = "SavingsPlansCoverages"
CE_SP_COVERAGE_TOKEN_OUT = "NextToken"
CE_SP_COVERAGE_TOKEN_IN = "NextToken"
CE_SP_COVERAGE_PCT_PATH = ("Coverage", "CoveragePercentage")

CE_SP_UTIL_RESULT = "SavingsPlansUtilizationsByTime"
CE_SP_UTIL_PCT_PATH = ("Utilization", "UtilizationPercentage")
# GetSavingsPlansUtilization has no pagination token in the model.

CE_RI_UTIL_RESULT = "UtilizationsByTime"
CE_RI_UTIL_TOKEN_OUT = "NextPageToken"
CE_RI_UTIL_TOKEN_IN = "NextPageToken"
CE_RI_UTIL_PCT_PATH = ("Total", "UtilizationPercentage")

CE_COST_USAGE_TOKEN_OUT = "NextPageToken"
CE_COST_USAGE_TOKEN_IN = "NextPageToken"
CE_COST_USAGE_RESULT = "ResultsByTime"

# ---- Savings Plans service ---------------------------------------------------
SP_DESCRIBE_RESULT = "savingsPlans"
SP_DESCRIBE_TOKEN_OUT = "nextToken"
SP_DESCRIBE_TOKEN_IN = "nextToken"

# ---- Inventory ---------------------------------------------------------------
EC2_INSTANCES_RESULT = "Reservations"
EC2_INSTANCES_TOKEN_OUT = "NextToken"
EC2_INSTANCES_TOKEN_IN = "NextToken"

RDS_INSTANCES_RESULT = "DBInstances"
RDS_INSTANCES_TOKEN_OUT = "Marker"
RDS_INSTANCES_TOKEN_IN = "Marker"

RDS_CLUSTERS_RESULT = "DBClusters"
RDS_CLUSTERS_TOKEN_OUT = "Marker"
RDS_CLUSTERS_TOKEN_IN = "Marker"

EKS_CLUSTERS_RESULT = "clusters"
EKS_CLUSTERS_TOKEN_OUT = "nextToken"
EKS_CLUSTERS_TOKEN_IN = "nextToken"

CACHE_CLUSTERS_RESULT = "CacheClusters"
CACHE_CLUSTERS_TOKEN_OUT = "Marker"
CACHE_CLUSTERS_TOKEN_IN = "Marker"

# ---- Posture fields (QBR Tier B): read from the SAME describe responses ------
EC2_POSTURE_PATHS = (
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].Architecture",
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].MetadataOptions.HttpTokens",
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].PublicIpAddress",
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].Placement.AvailabilityZone",
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].InstanceType",
    f"{EC2_INSTANCES_RESULT}.[].Instances.[].State.Name",
)
RDS_INSTANCE_POSTURE_PATHS = tuple(
    f"{RDS_INSTANCES_RESULT}.[].{f}"
    for f in (
        "DBInstanceIdentifier", "Engine", "EngineVersion", "MultiAZ",
        "BackupRetentionPeriod", "StorageEncrypted", "PubliclyAccessible",
        "DBClusterIdentifier",
    )
)
RDS_CLUSTER_POSTURE_PATHS = tuple(
    f"{RDS_CLUSTERS_RESULT}.[].{f}"
    for f in (
        "DBClusterIdentifier", "Engine", "EngineVersion", "MultiAZ",
        "BackupRetentionPeriod", "StorageEncrypted", "DBClusterMembers",
    )
)
EKS_DESCRIBE_RESULT = "cluster"
EKS_POSTURE_PATHS = (
    "cluster.version",
    "cluster.resourcesVpcConfig.endpointPublicAccess",
    "cluster.resourcesVpcConfig.publicAccessCidrs",
    "cluster.logging.clusterLogging.[].enabled",
    "cluster.logging.clusterLogging.[].types",
    "cluster.upgradePolicy.supportType",
)
CACHE_POSTURE_PATHS = tuple(
    f"{CACHE_CLUSTERS_RESULT}.[].{f}"
    for f in (
        "CacheClusterId", "Engine", "EngineVersion", "ReplicationGroupId",
        "PreferredAvailabilityZone", "CacheNodeType",
    )
)
EC2_NAT_RESULT = "NatGateways"
EC2_NAT_TOKEN_OUT = "NextToken"
EC2_NAT_TOKEN_IN = "NextToken"
EC2_ADDRESSES_RESULT = "Addresses"
ELBV2_LB_RESULT = "LoadBalancers"
ELBV2_LB_TOKEN_OUT = "NextMarker"
ELBV2_LB_TOKEN_IN = "Marker"

# ---- Cross-account / network (Phase 4) ---------------------------------------
EC2_PEERING_RESULT = "VpcPeeringConnections"
EC2_PEERING_TOKEN_OUT = "NextToken"
EC2_PEERING_TOKEN_IN = "NextToken"

EC2_TGW_ATTACH_RESULT = "TransitGatewayAttachments"
EC2_TGW_ATTACH_TOKEN_OUT = "NextToken"
EC2_TGW_ATTACH_TOKEN_IN = "NextToken"

EC2_SG_RESULT = "SecurityGroups"
EC2_SG_TOKEN_OUT = "NextToken"
EC2_SG_TOKEN_IN = "NextToken"

EC2_VPCE_RESULT = "VpcEndpoints"
EC2_VPCE_TOKEN_OUT = "NextToken"
EC2_VPCE_TOKEN_IN = "NextToken"

RAM_SHARES_RESULT = "resourceShares"
RAM_SHARES_TOKEN_OUT = "nextToken"
RAM_SHARES_TOKEN_IN = "nextToken"

RAM_PRINCIPALS_RESULT = "principals"
RAM_PRINCIPALS_TOKEN_OUT = "nextToken"
RAM_PRINCIPALS_TOKEN_IN = "nextToken"

ORGS_ACCOUNTS_RESULT = "Accounts"
ORGS_ACCOUNTS_TOKEN_OUT = "NextToken"
ORGS_ACCOUNTS_TOKEN_IN = "NextToken"

EC2_SG_OPEN_PATHS = (
    f"{EC2_SG_RESULT}.[].GroupId",
    f"{EC2_SG_RESULT}.[].IpPermissions.[].IpProtocol",
    f"{EC2_SG_RESULT}.[].IpPermissions.[].FromPort",
    f"{EC2_SG_RESULT}.[].IpPermissions.[].ToPort",
    f"{EC2_SG_RESULT}.[].IpPermissions.[].IpRanges.[].CidrIp",
    f"{EC2_SG_RESULT}.[].IpPermissions.[].Ipv6Ranges.[].CidrIpv6",
)


CONTRACTS: tuple[ApiCallContract, ...] = (
    ApiCallContract(
        id="ce.get_savings_plans_coverage",
        service="ce",
        operation="GetSavingsPlansCoverage",
        request_params=frozenset({"TimePeriod", "Granularity", "NextToken"}),
        response_paths=(
            CE_SP_COVERAGE_RESULT,
            f"{CE_SP_COVERAGE_RESULT}.[].TimePeriod.Start",
            f"{CE_SP_COVERAGE_RESULT}.[].Coverage.CoveragePercentage",
            CE_SP_COVERAGE_TOKEN_OUT,
        ),
        token_in=CE_SP_COVERAGE_TOKEN_IN,
        token_out=CE_SP_COVERAGE_TOKEN_OUT,
        result_key=CE_SP_COVERAGE_RESULT,
    ),
    ApiCallContract(
        id="ce.get_savings_plans_utilization",
        service="ce",
        operation="GetSavingsPlansUtilization",
        request_params=frozenset({"TimePeriod", "Granularity"}),
        response_paths=(
            CE_SP_UTIL_RESULT,
            f"{CE_SP_UTIL_RESULT}.[].TimePeriod.Start",
            f"{CE_SP_UTIL_RESULT}.[].Utilization.UtilizationPercentage",
            "Total",
        ),
        token_in=None,
        token_out=None,
        result_key=CE_SP_UTIL_RESULT,
    ),
    ApiCallContract(
        id="ce.get_reservation_utilization",
        service="ce",
        operation="GetReservationUtilization",
        request_params=frozenset({"TimePeriod", "Granularity", "NextPageToken"}),
        response_paths=(
            CE_RI_UTIL_RESULT,
            f"{CE_RI_UTIL_RESULT}.[].TimePeriod.Start",
            f"{CE_RI_UTIL_RESULT}.[].Total.UtilizationPercentage",
            CE_RI_UTIL_TOKEN_OUT,
        ),
        token_in=CE_RI_UTIL_TOKEN_IN,
        token_out=CE_RI_UTIL_TOKEN_OUT,
        result_key=CE_RI_UTIL_RESULT,
    ),
    ApiCallContract(
        id="ce.get_cost_and_usage",
        service="ce",
        operation="GetCostAndUsage",
        request_params=frozenset(
            {"TimePeriod", "Granularity", "Metrics", "GroupBy", "NextPageToken"}
        ),
        response_paths=(CE_COST_USAGE_RESULT, CE_COST_USAGE_TOKEN_OUT),
        token_in=CE_COST_USAGE_TOKEN_IN,
        token_out=CE_COST_USAGE_TOKEN_OUT,
        result_key=CE_COST_USAGE_RESULT,
    ),
    ApiCallContract(
        id="savingsplans.describe_savings_plans",
        service="savingsplans",
        operation="DescribeSavingsPlans",
        request_params=frozenset({"nextToken", "maxResults"}),
        response_paths=(SP_DESCRIBE_RESULT, SP_DESCRIBE_TOKEN_OUT),
        token_in=SP_DESCRIBE_TOKEN_IN,
        token_out=SP_DESCRIBE_TOKEN_OUT,
        result_key=SP_DESCRIBE_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_instances",
        service="ec2",
        operation="DescribeInstances",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(EC2_INSTANCES_RESULT, EC2_INSTANCES_TOKEN_OUT, *EC2_POSTURE_PATHS),
        token_in=EC2_INSTANCES_TOKEN_IN,
        token_out=EC2_INSTANCES_TOKEN_OUT,
        result_key=EC2_INSTANCES_RESULT,
    ),
    ApiCallContract(
        id="rds.describe_db_instances",
        service="rds",
        operation="DescribeDBInstances",
        request_params=frozenset({"Marker", "MaxRecords"}),
        response_paths=(RDS_INSTANCES_RESULT, RDS_INSTANCES_TOKEN_OUT, *RDS_INSTANCE_POSTURE_PATHS),
        token_in=RDS_INSTANCES_TOKEN_IN,
        token_out=RDS_INSTANCES_TOKEN_OUT,
        result_key=RDS_INSTANCES_RESULT,
    ),
    ApiCallContract(
        id="rds.describe_db_clusters",
        service="rds",
        operation="DescribeDBClusters",
        request_params=frozenset({"Marker", "MaxRecords"}),
        response_paths=(RDS_CLUSTERS_RESULT, RDS_CLUSTERS_TOKEN_OUT, *RDS_CLUSTER_POSTURE_PATHS),
        token_in=RDS_CLUSTERS_TOKEN_IN,
        token_out=RDS_CLUSTERS_TOKEN_OUT,
        result_key=RDS_CLUSTERS_RESULT,
    ),
    ApiCallContract(
        id="eks.list_clusters",
        service="eks",
        operation="ListClusters",
        request_params=frozenset({"nextToken", "maxResults"}),
        response_paths=(EKS_CLUSTERS_RESULT, EKS_CLUSTERS_TOKEN_OUT),
        token_in=EKS_CLUSTERS_TOKEN_IN,
        token_out=EKS_CLUSTERS_TOKEN_OUT,
        result_key=EKS_CLUSTERS_RESULT,
    ),
    ApiCallContract(
        id="elasticache.describe_cache_clusters",
        service="elasticache",
        operation="DescribeCacheClusters",
        request_params=frozenset({"Marker", "MaxRecords"}),
        response_paths=(CACHE_CLUSTERS_RESULT, CACHE_CLUSTERS_TOKEN_OUT, *CACHE_POSTURE_PATHS),
        token_in=CACHE_CLUSTERS_TOKEN_IN,
        token_out=CACHE_CLUSTERS_TOKEN_OUT,
        result_key=CACHE_CLUSTERS_RESULT,
    ),
    ApiCallContract(
        id="eks.describe_cluster",
        service="eks",
        operation="DescribeCluster",
        request_params=frozenset({"name"}),
        response_paths=(EKS_DESCRIBE_RESULT, *EKS_POSTURE_PATHS),
        token_in=None,
        token_out=None,
        result_key=EKS_DESCRIBE_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_nat_gateways",
        service="ec2",
        operation="DescribeNatGateways",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            EC2_NAT_RESULT,
            f"{EC2_NAT_RESULT}.[].NatGatewayId",
            f"{EC2_NAT_RESULT}.[].State",
            f"{EC2_NAT_RESULT}.[].VpcId",
            EC2_NAT_TOKEN_OUT,
        ),
        token_in=EC2_NAT_TOKEN_IN,
        token_out=EC2_NAT_TOKEN_OUT,
        result_key=EC2_NAT_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_addresses",
        service="ec2",
        operation="DescribeAddresses",
        request_params=frozenset(),
        response_paths=(
            EC2_ADDRESSES_RESULT,
            f"{EC2_ADDRESSES_RESULT}.[].AllocationId",
            f"{EC2_ADDRESSES_RESULT}.[].AssociationId",
            f"{EC2_ADDRESSES_RESULT}.[].PublicIp",
        ),
        token_in=None,
        token_out=None,
        result_key=EC2_ADDRESSES_RESULT,
    ),
    ApiCallContract(
        id="elbv2.describe_load_balancers",
        service="elbv2",
        operation="DescribeLoadBalancers",
        request_params=frozenset({"Marker", "PageSize"}),
        response_paths=(
            ELBV2_LB_RESULT,
            f"{ELBV2_LB_RESULT}.[].LoadBalancerArn",
            f"{ELBV2_LB_RESULT}.[].Scheme",
            f"{ELBV2_LB_RESULT}.[].Type",
            ELBV2_LB_TOKEN_OUT,
        ),
        token_in=ELBV2_LB_TOKEN_IN,
        token_out=ELBV2_LB_TOKEN_OUT,
        result_key=ELBV2_LB_RESULT,
    ),
    ApiCallContract(
        id="support.describe_cases",
        service="support",
        operation="DescribeCases",
        request_params=frozenset(
            {
                "includeResolvedCases",
                "includeCommunications",
                "afterTime",
                "maxResults",
                "nextToken",
            }
        ),
        response_paths=("cases", "nextToken"),
        token_in="nextToken",
        token_out="nextToken",
        result_key="cases",
    ),
    ApiCallContract(
        id="cost_optimization_hub.list_recommendations",
        service="cost-optimization-hub",
        operation="ListRecommendations",
        request_params=frozenset(
            {"includeAllRecommendations", "maxResults", "nextToken"}
        ),
        response_paths=(
            "items",
            "items.[].recommendationId",
            "items.[].accountId",
            "items.[].region",
            "items.[].resourceId",
            "items.[].currentResourceType",
            "items.[].recommendedResourceType",
            "items.[].estimatedMonthlySavings",
            "items.[].estimatedSavingsPercentage",
            "items.[].actionType",
            "items.[].implementationEffort",
            "items.[].currencyCode",
            "nextToken",
        ),
        token_in="nextToken",
        token_out="nextToken",
        result_key="items",
    ),
    ApiCallContract(
        id="trustedadvisor.list_recommendations",
        service="trustedadvisor",
        operation="ListRecommendations",
        request_params=frozenset({"maxResults", "nextToken"}),
        response_paths=(
            "recommendationSummaries",
            "recommendationSummaries.[].status",
            "recommendationSummaries.[].pillars",
            "recommendationSummaries.[].awsServices",
            "recommendationSummaries.[].resourcesAggregates",
            "nextToken",
        ),
        token_in="nextToken",
        token_out="nextToken",
        result_key="recommendationSummaries",
    ),
    ApiCallContract(
        id="ce.get_dimension_values",
        service="ce",
        operation="GetDimensionValues",
        request_params=frozenset(
            {"TimePeriod", "Dimension", "Context", "NextPageToken"}
        ),
        response_paths=("DimensionValues", "NextPageToken"),
        token_in="NextPageToken",
        token_out="NextPageToken",
        result_key="DimensionValues",
    ),
    ApiCallContract(
        id="ec2.describe_vpc_peering_connections",
        service="ec2",
        operation="DescribeVpcPeeringConnections",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            EC2_PEERING_RESULT,
            f"{EC2_PEERING_RESULT}.[].RequesterVpcInfo.OwnerId",
            f"{EC2_PEERING_RESULT}.[].AccepterVpcInfo.OwnerId",
            EC2_PEERING_TOKEN_OUT,
        ),
        token_in=EC2_PEERING_TOKEN_IN,
        token_out=EC2_PEERING_TOKEN_OUT,
        result_key=EC2_PEERING_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_transit_gateway_attachments",
        service="ec2",
        operation="DescribeTransitGatewayAttachments",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            EC2_TGW_ATTACH_RESULT,
            f"{EC2_TGW_ATTACH_RESULT}.[].ResourceOwnerId",
            f"{EC2_TGW_ATTACH_RESULT}.[].TransitGatewayOwnerId",
            EC2_TGW_ATTACH_TOKEN_OUT,
        ),
        token_in=EC2_TGW_ATTACH_TOKEN_IN,
        token_out=EC2_TGW_ATTACH_TOKEN_OUT,
        result_key=EC2_TGW_ATTACH_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_security_groups",
        service="ec2",
        operation="DescribeSecurityGroups",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            EC2_SG_RESULT,
            f"{EC2_SG_RESULT}.[].IpPermissions.[].UserIdGroupPairs.[].UserId",
            EC2_SG_TOKEN_OUT,
            *EC2_SG_OPEN_PATHS,
        ),
        token_in=EC2_SG_TOKEN_IN,
        token_out=EC2_SG_TOKEN_OUT,
        result_key=EC2_SG_RESULT,
    ),
    ApiCallContract(
        id="ec2.describe_vpc_endpoints",
        service="ec2",
        operation="DescribeVpcEndpoints",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            EC2_VPCE_RESULT,
            f"{EC2_VPCE_RESULT}.[].OwnerId",
            EC2_VPCE_TOKEN_OUT,
        ),
        token_in=EC2_VPCE_TOKEN_IN,
        token_out=EC2_VPCE_TOKEN_OUT,
        result_key=EC2_VPCE_RESULT,
    ),
    ApiCallContract(
        id="ram.get_resource_shares",
        service="ram",
        operation="GetResourceShares",
        request_params=frozenset(
            {"resourceOwner", "nextToken", "maxResults"}
        ),
        response_paths=(
            RAM_SHARES_RESULT,
            f"{RAM_SHARES_RESULT}.[].owningAccountId",
            RAM_SHARES_TOKEN_OUT,
        ),
        token_in=RAM_SHARES_TOKEN_IN,
        token_out=RAM_SHARES_TOKEN_OUT,
        result_key=RAM_SHARES_RESULT,
    ),
    ApiCallContract(
        id="ram.list_principals",
        service="ram",
        operation="ListPrincipals",
        request_params=frozenset(
            {"resourceOwner", "nextToken", "maxResults"}
        ),
        response_paths=(
            RAM_PRINCIPALS_RESULT,
            f"{RAM_PRINCIPALS_RESULT}.[].id",
            RAM_PRINCIPALS_TOKEN_OUT,
        ),
        token_in=RAM_PRINCIPALS_TOKEN_IN,
        token_out=RAM_PRINCIPALS_TOKEN_OUT,
        result_key=RAM_PRINCIPALS_RESULT,
    ),
    ApiCallContract(
        id="organizations.list_accounts",
        service="organizations",
        operation="ListAccounts",
        request_params=frozenset({"NextToken", "MaxResults"}),
        response_paths=(
            ORGS_ACCOUNTS_RESULT,
            f"{ORGS_ACCOUNTS_RESULT}.[].Id",
            ORGS_ACCOUNTS_TOKEN_OUT,
        ),
        token_in=ORGS_ACCOUNTS_TOKEN_IN,
        token_out=ORGS_ACCOUNTS_TOKEN_OUT,
        result_key=ORGS_ACCOUNTS_RESULT,
    ),
)


def contract_by_id(contract_id: str) -> ApiCallContract:
    for c in CONTRACTS:
        if c.id == contract_id:
            return c
    raise KeyError(contract_id)
