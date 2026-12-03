"""Standing organisation/account registry (Phase 7). Replaces per-TAM portfolios."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Protocol

from botocore.exceptions import ClientError

from config.settings import load_settings

log = logging.getLogger(__name__)

ACCOUNT_RE = re.compile(r"^\d{12}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_ANGLE = re.compile(r"[<>]")

ManagementStatus = Literal["unverified", "verified", "unreachable"]
ModeReason = Literal[
    "user_opted_out", "spans_organisations", "management_unverified"
]


def org_pk(org_id: str) -> str:
    return f"ORG#{org_id}"


def org_meta_sk() -> str:
    return "META"


def account_sk(account_id: str) -> str:
    return f"ACCT#{account_id}"


def account_pk(account_id: str) -> str:
    """Reverse index: an account belongs to exactly one organisation."""
    return f"ACCT#{account_id}"


def version_pk() -> str:
    return "REGISTRY"


def version_sk() -> str:
    return "VERSION"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class OrgMeta:
    org_id: str
    display_name: str
    management_id: str | None = None
    readonly_role_name: str | None = None
    external_id_param: str | None = None  # SSM parameter *name* only
    management_status: ManagementStatus = "unverified"
    verified_at: str | None = None


@dataclass(frozen=True)
class RegistryAccount:
    account_id: str
    name: str = ""
    environment: str | None = None
    status: str = "verified"
    added_at: str | None = None


@dataclass(frozen=True)
class ManagementModeResult:
    mode: int  # 1 = management, 2 = per-member
    management_id: str | None
    mode_reason: ModeReason | None


def sanitize_requested_by(raw: str | None) -> str:
    """Optional free-text audit field. Never trust for authorisation."""
    text = _CTRL.sub("", (raw or "").strip())
    if _ANGLE.search(text):
        raise ValueError("requested_by must not contain < or >")
    return text[:60]


def resolve_management_mode(
    *,
    use_management: bool,
    selected_account_ids: list[str],
    org_by_id: dict[str, OrgMeta],
    account_to_org: dict[str, str],
) -> ManagementModeResult:
    """Mode 1 only when opted in, same org, and management_status=verified."""
    if not use_management:
        return ManagementModeResult(
            mode=2, management_id=None, mode_reason="user_opted_out"
        )
    org_ids = {
        account_to_org[a]
        for a in selected_account_ids
        if a in account_to_org
    }
    if len(org_ids) != 1:
        return ManagementModeResult(
            mode=2, management_id=None, mode_reason="spans_organisations"
        )
    org = org_by_id[next(iter(org_ids))]
    if org.management_status != "verified" or not org.management_id:
        return ManagementModeResult(
            mode=2, management_id=None, mode_reason="management_unverified"
        )
    return ManagementModeResult(
        mode=1, management_id=org.management_id, mode_reason=None
    )


class RegistryStore(Protocol):
    def get_version(self) -> tuple[int, str | None]: ...

    def list_registry(self) -> dict[str, Any]: ...

    def put_org(self, org: OrgMeta) -> None: ...

    def put_account(self, *, org_id: str, account: RegistryAccount) -> None: ...


@dataclass
class FakeRegistryStore:
    """In-memory store for offline tests (no AWS)."""

    orgs: dict[str, OrgMeta] = field(default_factory=dict)
    accounts: dict[str, tuple[str, RegistryAccount]] = field(default_factory=dict)
    version: int = 0
    updated_at: str | None = None

    def _bump(self) -> None:
        self.version += 1
        self.updated_at = _now_iso()

    def get_version(self) -> tuple[int, str | None]:
        return self.version, self.updated_at

    def put_org(self, org: OrgMeta) -> None:
        self.orgs[org.org_id] = org
        self._bump()

    def put_account(self, *, org_id: str, account: RegistryAccount) -> None:
        if not ACCOUNT_RE.match(account.account_id):
            raise ValueError("account_id must be 12 digits")
        if org_id not in self.orgs:
            raise ValueError(f"unknown organisation {org_id}")
        existing = self.accounts.get(account.account_id)
        if existing and existing[0] != org_id:
            raise ValueError(
                f"account {account.account_id} already belongs to {existing[0]}"
            )
        acct = RegistryAccount(
            account_id=account.account_id,
            name=account.name,
            environment=account.environment,
            status=account.status,
            added_at=account.added_at or _now_iso(),
        )
        self.accounts[account.account_id] = (org_id, acct)
        self._bump()

    def list_registry(self) -> dict[str, Any]:
        organisations = []
        for org_id in sorted(self.orgs):
            org = self.orgs[org_id]
            accts = sorted(
                (a for oid, a in self.accounts.values() if oid == org_id),
                key=lambda a: a.account_id,
            )
            organisations.append(
                {
                    "org_id": org.org_id,
                    "display_name": org.display_name,
                    "management_id": org.management_id,
                    "management_status": org.management_status,
                    "readonly_role_name": org.readonly_role_name,
                    "external_id_param": org.external_id_param,
                    "verified_at": org.verified_at,
                    "accounts": [
                        {
                            "account_id": a.account_id,
                            "name": a.name,
                            "environment": a.environment,
                            "status": a.status,
                            "added_at": a.added_at,
                        }
                        for a in accts
                    ],
                }
            )
        return {
            "version": self.version,
            "updated_at": self.updated_at,
            "organisations": organisations,
        }

    def account_to_org_map(self) -> dict[str, str]:
        return {aid: oid for aid, (oid, _) in self.accounts.items()}

    def org_by_id_map(self) -> dict[str, OrgMeta]:
        return dict(self.orgs)


class DynamoRegistryStore:
    """DynamoDB-backed registry. Surfaces AccessDenied (D14) instead of swallowing."""

    def __init__(self, table_name: str | None = None, *, client: Any | None = None) -> None:
        settings = load_settings()
        self.table_name = table_name or settings.REGISTRY_TABLE
        self._client = client
        self._resource_table = None

    def _table(self):
        if self._resource_table is not None:
            return self._resource_table
        import boto3

        settings = load_settings()
        if not self.table_name:
            raise RuntimeError("REGISTRY_TABLE is not configured")
        ddb = boto3.resource("dynamodb", region_name=settings.AWS_REGION)
        self._resource_table = ddb.Table(self.table_name)
        return self._resource_table

    def _tx_client(self):
        return self._client or self._table().meta.client

    @staticmethod
    def _serialise(item: dict[str, Any]) -> dict[str, Any]:
        from boto3.dynamodb.types import TypeSerializer

        ser = TypeSerializer()
        return {k: ser.serialize(v) for k, v in item.items() if v is not None}

    def _bump_item(self) -> dict[str, Any]:
        """The version bump as a transaction item (so it commits with the write)."""
        return {
            "Update": {
                "TableName": self.table_name,
                "Key": {"pk": {"S": version_pk()}, "sk": {"S": version_sk()}},
                "UpdateExpression": "ADD #v :one SET updated_at = :u",
                "ExpressionAttributeNames": {"#v": "version"},
                "ExpressionAttributeValues": {":one": {"N": "1"}, ":u": {"S": _now_iso()}},
            }
        }

    def _transact(self, items: list[dict[str, Any]]) -> None:
        self._tx_client().transact_write_items(TransactItems=items)

    def get_version(self) -> tuple[int, str | None]:
        try:
            item = self._table().get_item(
                Key={"pk": version_pk(), "sk": version_sk()}
            ).get("Item")
        except ClientError as exc:
            self._raise_access(exc)
            raise
        if not item:
            return 0, None
        return int(item.get("version") or 0), item.get("updated_at")

    def put_org(self, org: OrgMeta) -> None:
        settings = load_settings()
        item = {
            "pk": org_pk(org.org_id),
            "sk": org_meta_sk(),
            "org_id": org.org_id,
            "display_name": org.display_name,
            "management_id": org.management_id,
            "readonly_role_name": org.readonly_role_name or settings.READONLY_ROLE_NAME,
            "external_id_param": org.external_id_param,
            "management_status": org.management_status,
            "verified_at": org.verified_at,
        }
        try:
            # One transaction: the org row and the version bump commit together.
            self._transact(
                [
                    {"Put": {"TableName": self.table_name, "Item": self._serialise(item)}},
                    self._bump_item(),
                ]
            )
        except ClientError as exc:
            self._raise_access(exc)
            raise

    def put_account(self, *, org_id: str, account: RegistryAccount) -> None:
        if not ACCOUNT_RE.match(account.account_id):
            raise ValueError("account_id must be 12 digits")
        added = account.added_at or _now_iso()
        reverse = {
            "pk": account_pk(account.account_id),
            "sk": "ORG",
            "org_id": org_id,
            "account_id": account.account_id,
        }
        item = {
            "pk": org_pk(org_id),
            "sk": account_sk(account.account_id),
            "account_id": account.account_id,
            "name": account.name,
            "environment": account.environment,
            "status": account.status,
            "added_at": added,
        }
        try:
            # All-or-nothing: guard (account belongs to one org), the account row and
            # the version bump. A failure can no longer leave a guard with no account.
            self._transact(
                [
                    {
                        "Put": {
                            "TableName": self.table_name,
                            "Item": self._serialise(reverse),
                            "ConditionExpression": "attribute_not_exists(pk) OR org_id = :oid",
                            "ExpressionAttributeValues": {":oid": {"S": org_id}},
                        }
                    },
                    {"Put": {"TableName": self.table_name, "Item": self._serialise(item)}},
                    self._bump_item(),
                ]
            )
        except ClientError as exc:
            code = (exc.response.get("Error") or {}).get("Code")
            if code == "TransactionCanceledException":
                reasons = [r.get("Code") for r in exc.response.get("CancellationReasons") or []]
                if reasons and reasons[0] == "ConditionalCheckFailed":
                    raise ValueError(
                        f"account {account.account_id} already belongs to another organisation"
                    ) from exc
            self._raise_access(exc)
            raise

    def list_registry(self) -> dict[str, Any]:
        table = self._table()
        try:
            version, updated_at = self.get_version()
            # Scan is fine for admin-seeded standing lists; Query per ORG when scale needs it.
            resp = table.scan()
            items = list(resp.get("Items") or [])
            while resp.get("LastEvaluatedKey"):
                resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
                items.extend(resp.get("Items") or [])
        except ClientError as exc:
            self._raise_access(exc)
            raise

        orgs: dict[str, dict[str, Any]] = {}
        accounts_by_org: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            pk = str(item.get("pk") or "")
            sk = str(item.get("sk") or "")
            if pk.startswith("ORG#") and sk == "META":
                oid = str(item.get("org_id") or pk.removeprefix("ORG#"))
                orgs[oid] = {
                    "org_id": oid,
                    "display_name": item.get("display_name") or oid,
                    "management_id": item.get("management_id"),
                    "management_status": item.get("management_status") or "unverified",
                    "readonly_role_name": item.get("readonly_role_name"),
                    "external_id_param": item.get("external_id_param"),
                    "verified_at": item.get("verified_at"),
                    "accounts": [],
                }
            elif pk.startswith("ORG#") and sk.startswith("ACCT#"):
                oid = pk.removeprefix("ORG#")
                accounts_by_org.setdefault(oid, []).append(
                    {
                        "account_id": item.get("account_id") or sk.removeprefix("ACCT#"),
                        "name": item.get("name") or "",
                        "environment": item.get("environment"),
                        "status": item.get("status") or "verified",
                        "added_at": item.get("added_at"),
                    }
                )
        organisations = []
        for oid in sorted(orgs):
            row = dict(orgs[oid])
            row["accounts"] = sorted(
                accounts_by_org.get(oid, []), key=lambda a: a["account_id"]
            )
            organisations.append(row)
        return {
            "version": version,
            "updated_at": updated_at,
            "organisations": organisations,
        }

    @staticmethod
    def _raise_access(exc: ClientError) -> None:
        code = (exc.response.get("Error") or {}).get("Code")
        if code in {"AccessDeniedException", "AccessDenied"}:
            log.error("registry AccessDenied (D14): %s", code)
            raise PermissionError(
                "registry table AccessDenied — API role needs dynamodb:Query/GetItem"
            ) from exc


def load_registry_store() -> RegistryStore:
    settings = load_settings()
    if settings.REGISTRY_TABLE:
        return DynamoRegistryStore(settings.REGISTRY_TABLE)
    # Offline / unset: empty fake so the API stays callable.
    return FakeRegistryStore()


def registry_to_legacy_portfolio(registry: dict[str, Any], *, tam_id: str) -> dict[str, Any]:
    """Deprecated GET /portfolio shape for one release."""
    customers = []
    flat_ids: list[str] = []
    for org in registry.get("organisations") or []:
        members = [str(a["account_id"]) for a in (org.get("accounts") or [])]
        flat_ids.extend(members)
        customers.append(
            {
                "customer_id": str(org.get("org_id")),
                "customer_name": str(org.get("display_name") or org.get("org_id")),
                "management_id": org.get("management_id"),
                "member_account_ids": members,
            }
        )
    # Dedupe flat list preserving order
    seen: set[str] = set()
    account_ids = []
    for a in flat_ids:
        if a not in seen:
            seen.add(a)
            account_ids.append(a)
    return {
        "tam_id": tam_id,
        "customers": customers,
        "account_ids": account_ids,
        "deprecated": True,
        "deprecation": "Use GET /registry; /portfolio is a legacy alias.",
    }


def registry_maps(
    registry: dict[str, Any],
) -> tuple[dict[str, OrgMeta], dict[str, str]]:
    org_by_id: dict[str, OrgMeta] = {}
    account_to_org: dict[str, str] = {}
    for org in registry.get("organisations") or []:
        oid = str(org["org_id"])
        org_by_id[oid] = OrgMeta(
            org_id=oid,
            display_name=str(org.get("display_name") or oid),
            management_id=org.get("management_id"),
            readonly_role_name=org.get("readonly_role_name"),
            external_id_param=org.get("external_id_param"),
            management_status=org.get("management_status") or "unverified",  # type: ignore[arg-type]
            verified_at=org.get("verified_at"),
        )
        for acct in org.get("accounts") or []:
            account_to_org[str(acct["account_id"])] = oid
    return org_by_id, account_to_org


__all__ = [
    "ACCOUNT_RE",
    "DynamoRegistryStore",
    "FakeRegistryStore",
    "ManagementModeResult",
    "OrgMeta",
    "RegistryAccount",
    "RegistryStore",
    "account_pk",
    "account_sk",
    "load_registry_store",
    "org_meta_sk",
    "org_pk",
    "registry_maps",
    "registry_to_legacy_portfolio",
    "resolve_management_mode",
    "sanitize_requested_by",
    "version_pk",
    "version_sk",
    "asdict",
]
