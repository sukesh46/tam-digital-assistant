#!/usr/bin/env python3
"""Seed the organisation/account registry. Dry-run by default; requires --yes to write.

Usage:
  python deploy/seed_registry.py path/to/registry.json
  python deploy/seed_registry.py path/to/registry.csv --yes
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.api.registry import (  # noqa: E402
    DynamoRegistryStore,
    FakeRegistryStore,
    OrgMeta,
    RegistryAccount,
    load_registry_store,
)


def _load_input(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if isinstance(data, list):
            return {"organisations": data}
        return data
    # CSV: org_id,display_name,management_id,management_status,account_id,account_name,environment
    orgs: dict[str, dict[str, Any]] = {}
    reader = csv.DictReader(text.splitlines())
    for row in reader:
        oid = (row.get("org_id") or "").strip()
        if not oid:
            continue
        org = orgs.setdefault(
            oid,
            {
                "org_id": oid,
                "display_name": (row.get("display_name") or oid).strip(),
                "management_id": (row.get("management_id") or "").strip() or None,
                "management_status": (row.get("management_status") or "unverified").strip(),
                "external_id_param": (row.get("external_id_param") or "").strip() or None,
                "accounts": [],
            },
        )
        aid = (row.get("account_id") or "").strip()
        if aid:
            org["accounts"].append(
                {
                    "account_id": aid,
                    "name": (row.get("account_name") or "").strip(),
                    "environment": (row.get("environment") or "").strip() or None,
                    "status": (row.get("account_status") or "verified").strip(),
                }
            )
    return {"organisations": list(orgs.values())}


def _desired_items(data: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """Flatten desired state to (pk, sk, attrs) for diffing."""
    out: list[tuple[str, str, dict[str, Any]]] = []
    for org in data.get("organisations") or []:
        oid = str(org["org_id"])
        out.append(
            (
                f"ORG#{oid}",
                "META",
                {
                    "org_id": oid,
                    "display_name": org.get("display_name"),
                    "management_id": org.get("management_id"),
                    "management_status": org.get("management_status") or "unverified",
                    "external_id_param": org.get("external_id_param"),
                },
            )
        )
        for acct in org.get("accounts") or []:
            aid = str(acct["account_id"])
            out.append(
                (
                    f"ORG#{oid}",
                    f"ACCT#{aid}",
                    {
                        "account_id": aid,
                        "name": acct.get("name") or "",
                        "environment": acct.get("environment"),
                        "status": acct.get("status") or "verified",
                    },
                )
            )
    return out


def diff_registry(current: dict[str, Any], desired: dict[str, Any]) -> dict[str, Any]:
    cur = {(pk, sk): attrs for pk, sk, attrs in _desired_items(current)}
    # Rebuild current from list_registry shape
    cur = {}
    for org in current.get("organisations") or []:
        oid = str(org["org_id"])
        cur[(f"ORG#{oid}", "META")] = {
            "org_id": oid,
            "display_name": org.get("display_name"),
            "management_id": org.get("management_id"),
            "management_status": org.get("management_status"),
            "external_id_param": org.get("external_id_param"),
        }
        for acct in org.get("accounts") or []:
            aid = str(acct["account_id"])
            cur[(f"ORG#{oid}", f"ACCT#{aid}")] = {
                "account_id": aid,
                "name": acct.get("name") or "",
                "environment": acct.get("environment"),
                "status": acct.get("status") or "verified",
            }
    des = {(pk, sk): attrs for pk, sk, attrs in _desired_items(desired)}
    added = {k: des[k] for k in des.keys() - cur.keys()}
    removed = {k: cur[k] for k in cur.keys() - des.keys()}
    changed = {
        k: {"from": cur[k], "to": des[k]}
        for k in cur.keys() & des.keys()
        if cur[k] != des[k]
    }
    return {
        "added": {f"{a}/{b}": v for (a, b), v in added.items()},
        "removed": {f"{a}/{b}": v for (a, b), v in removed.items()},
        "changed": {f"{a}/{b}": v for (a, b), v in changed.items()},
    }


def apply_desired(store: Any, desired: dict[str, Any]) -> None:
    for org in desired.get("organisations") or []:
        store.put_org(
            OrgMeta(
                org_id=str(org["org_id"]),
                display_name=str(org.get("display_name") or org["org_id"]),
                management_id=org.get("management_id"),
                external_id_param=org.get("external_id_param"),
                management_status=org.get("management_status") or "unverified",
            )
        )
        for acct in org.get("accounts") or []:
            store.put_account(
                org_id=str(org["org_id"]),
                account=RegistryAccount(
                    account_id=str(acct["account_id"]),
                    name=str(acct.get("name") or ""),
                    environment=acct.get("environment"),
                    status=str(acct.get("status") or "verified"),
                ),
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON or CSV registry file")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Actually write. Default is dry-run (print diff only).",
    )
    parser.add_argument(
        "--fake",
        action="store_true",
        help="Use in-memory store (offline dry-run of apply logic).",
    )
    args = parser.parse_args(argv)
    desired = _load_input(args.input)
    store: Any
    if args.fake:
        store = FakeRegistryStore()
    else:
        store = load_registry_store()
    current = store.list_registry()
    delta = diff_registry(current, desired)
    print(json.dumps({"dry_run": not args.yes, "diff": delta}, indent=2, default=str))
    if not args.yes:
        print("Dry-run only. Re-run with --yes to write.", file=sys.stderr)
        return 0
    if isinstance(store, FakeRegistryStore) and not args.fake:
        print("REGISTRY_TABLE unset; refusing to write.", file=sys.stderr)
        return 2
    apply_desired(store, desired)
    print(json.dumps({"written": True, "version": store.get_version()[0]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
