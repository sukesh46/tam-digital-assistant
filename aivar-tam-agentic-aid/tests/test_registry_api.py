"""Phase 7 — GET /registry ETag/304 and /portfolio alias (handler unit tests)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

from backend.api import handler as api_handler
from backend.api.registry import FakeRegistryStore, OrgMeta, RegistryAccount


def _event(method: str, path: str, *, headers: dict | None = None, body: dict | None = None) -> dict:
    return {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "headers": headers or {},
        "body": json.dumps(body) if body is not None else None,
    }


def _seed_store() -> FakeRegistryStore:
    store = FakeRegistryStore()
    store.put_org(
        OrgMeta(
            org_id="acme",
            display_name="Acme",
            management_id="111122223333",
            management_status="verified",
        )
    )
    store.put_account(
        org_id="acme",
        account=RegistryAccount(account_id="444455556666", name="App"),
    )
    return store


def test_get_registry_returns_etag(monkeypatch) -> None:
    store = _seed_store()
    with patch("backend.api.handler.load_registry_store", return_value=store):
        resp = api_handler.handler(_event("GET", "/api/registry"), None)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["version"] == 2
    assert body["organisations"][0]["org_id"] == "acme"
    assert resp["headers"]["ETag"] == '"2"'


def test_get_registry_304_when_etag_matches() -> None:
    store = _seed_store()
    with patch("backend.api.handler.load_registry_store", return_value=store):
        resp = api_handler.handler(
            _event(
                "GET",
                "/api/registry",
                headers={"if-none-match": '"2"'},
            ),
            None,
        )
    assert resp["statusCode"] == 304
    assert resp["body"] == ""


def test_portfolio_alias_legacy_shape() -> None:
    store = _seed_store()
    with patch("backend.api.handler.load_registry_store", return_value=store):
        resp = api_handler.handler(_event("GET", "/api/portfolio"), None)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["deprecated"] is True
    assert body["customers"][0]["customer_id"] == "acme"
    assert "444455556666" in body["account_ids"]


def test_post_jobs_stores_requested_by_and_mode_reason() -> None:
    store = _seed_store()
    captured: dict[str, Any] = {}

    def fake_create_job(**kwargs):
        captured.update(kwargs)
        return "job-1"

    with (
        patch("backend.api.handler.load_registry_store", return_value=store),
        patch("backend.api.handler.create_job", side_effect=fake_create_job),
        patch("backend.api.handler._invoke_runtime", return_value={"statusCode": 202, "body": "{}"}),
    ):
        resp = api_handler.handler(
            _event(
                "POST",
                "/api/jobs",
                body={
                    "customer_id": "acme",
                    "customer_name": "Acme",
                    "member_account_ids": ["444455556666"],
                    "management_id": None,
                    "use_management": False,
                    "requested_by": "Jordan Lee",
                    "period": {"start": "2026-07", "end": "2026-09"},
                    "report_type": "sbr",
                },
            ),
            None,
        )
    assert resp["statusCode"] == 202
    assert captured.get("requested_by") == "Jordan Lee"
    assert captured.get("mode_reason") == "user_opted_out"
