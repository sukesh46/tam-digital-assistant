"""Phase 7 — seed_registry dry-run / apply (offline)."""

from __future__ import annotations

import json
from pathlib import Path

from deploy.seed_registry import apply_desired, diff_registry, main
from backend.api.registry import FakeRegistryStore


def test_diff_and_dry_run(tmp_path: Path, capsys) -> None:
    src = tmp_path / "reg.json"
    src.write_text(
        json.dumps(
            {
                "organisations": [
                    {
                        "org_id": "acme",
                        "display_name": "Acme",
                        "management_id": "111122223333",
                        "management_status": "verified",
                        "accounts": [
                            {"account_id": "444455556666", "name": "App"},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    rc = main([str(src), "--fake"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] is True
    assert out["diff"]["added"]


def test_apply_with_yes_fake(tmp_path: Path) -> None:
    store = FakeRegistryStore()
    desired = {
        "organisations": [
            {
                "org_id": "acme",
                "display_name": "Acme",
                "management_status": "unverified",
                "accounts": [{"account_id": "444455556666", "name": "App"}],
            }
        ]
    }
    apply_desired(store, desired)
    body = store.list_registry()
    assert body["version"] == 2
    delta = diff_registry(body, desired)
    assert delta["added"] == {}
    assert delta["removed"] == {}
