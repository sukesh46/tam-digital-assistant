"""Fixed user-facing reason strings (from skills/.../insufficient-data.md)."""

from __future__ import annotations

COST_EXPLORER = "Cost Explorer is not enabled in this account or has no data yet."
COST_EXPLORER_HOW = "Enable Cost Explorer in the payer account and wait for data to populate."

COMMITMENTS = "No Savings Plans or Reserved Instance coverage data is available for this period."
COMMITMENTS_HOW = "Purchase Savings Plans or RIs, or wait until Cost Explorer has coverage metrics."

OPTIMIZATION = "Cost Optimization Hub is not enrolled in this account."
OPTIMIZATION_HOW = "Enrol Cost Optimization Hub in the payer account, then re-run the review."

TRUSTED_ADVISOR = (
    "Trusted Advisor checks need a Business, Enterprise On-Ramp or Enterprise Support plan."
)
TRUSTED_ADVISOR_HOW = "Upgrade the Support plan, then re-run the review."

SUPPORT = (
    "The Support API needs a Business, Enterprise On-Ramp or Enterprise Support plan."
)
SUPPORT_HOW = "Upgrade the Support plan, then re-run the review."

INVENTORY = "Inventory could not be collected for the selected accounts or regions."
INVENTORY_HOW = "Confirm the read-only role can describe compute resources in active regions."

SECURITY = "IAM security posture could not be collected for the selected accounts."
SECURITY_HOW = "Confirm the read-only role can call IAM summary and credential report APIs."

CROSS_ACCOUNT = (
    "Cross-account network references could not be collected for the selected accounts."
)
CROSS_ACCOUNT_HOW = (
    "Confirm the read-only role can describe VPC peering, transit gateway attachments, "
    "security groups, VPC endpoints, and RAM shares in active Regions."
)

DENIED = "The review role does not have permission to read this source."
DENIED_HOW = "Ask the customer to update the read-only review role."

ERROR = "This source could not be read during this run."
ERROR_HOW = "Re-run the review. If it repeats, contact the TAM team."

SOURCE_HOW: dict[str, str] = {
    "cost": COST_EXPLORER_HOW,
    "commitments": COMMITMENTS_HOW,
    "optimization": OPTIMIZATION_HOW,
    "trusted_advisor": TRUSTED_ADVISOR_HOW,
    "support": SUPPORT_HOW,
    "inventory": INVENTORY_HOW,
    "security": SECURITY_HOW,
    "cross_account": CROSS_ACCOUNT_HOW,
}

SOURCE_INSUFFICIENT: dict[str, str] = {
    "cost": COST_EXPLORER,
    "commitments": COMMITMENTS,
    "optimization": OPTIMIZATION,
    "trusted_advisor": TRUSTED_ADVISOR,
    "support": SUPPORT,
    "inventory": INVENTORY,
    "security": SECURITY,
    "cross_account": CROSS_ACCOUNT,
}
