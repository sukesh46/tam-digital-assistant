"""Phase 6 — LLM client, secrets, FakeGateway, digest (offline)."""

from __future__ import annotations

import importlib
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_KEYS = (
    "AWS_REGION",
    "MODEL_ID",
    "MODEL_REGION",
    "MODEL_PROVIDER",
    "LITELLM_BASE_URL",
    "LITELLM_MODEL",
    "LITELLM_API_KEY",
    "LITELLM_SECRET_ARN",
    "LLM_GATEWAY_BASE_URL",
    "LLM_GATEWAY_API_KEY",
    "LLM_GATEWAY_SECRET_ARN",
    "LLM_MODEL_AUTHOR",
    "LLM_MODEL_LIGHT",
    "DECK_AUTHORING_MODE",
    "SKILL_MODE",
    "CODE_PROTOCOL",
    "EXECUTION_MODE",
)


def _reload_settings(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_mod

    importlib.reload(settings_mod)
    return settings_mod.load_settings()


def test_retry_on_429_honours_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent.llm import client as llm_client
    from agent.llm.config import load_llm_config

    settings = _reload_settings(
        monkeypatch,
        MODEL_PROVIDER="gateway",
        LLM_GATEWAY_BASE_URL="https://gw.example",
        LLM_GATEWAY_API_KEY="sk-secret-value",
        LLM_MODEL_AUTHOR="sonnet-5-5-alias",
        LLM_MODEL_LIGHT="haiku-5-5-alias",
        LLM_MAX_ATTEMPTS="3",
    )
    cfg = load_llm_config(settings)
    sleeps: list[float] = []
    calls = {"n": 0}
    real_http = llm_client.urllib.error.HTTPError

    def boom(req, timeout=120):  # noqa: ANN001
        calls["n"] += 1
        if calls["n"] == 1:

            class H:
                def get(self, k, default=None):
                    return "1.5" if k == "Retry-After" else default

            e = real_http(req.full_url, 429, "TM", hdrs=None, fp=None)
            e.headers = H()
            raise e

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self) -> bytes:
                return json.dumps(
                    {"choices": [{"message": {"content": "ok-after-retry"}}]}
                ).encode()

        return _Resp()

    out = llm_client.chat_completions(
        cfg=cfg,
        model="sonnet-5-5-alias",
        system="s",
        user="u",
        sleep=lambda s: sleeps.append(s),
        urlopen=boom,
    )
    assert out == "ok-after-retry"
    assert sleeps == [1.5]
    assert calls["n"] == 2


def test_no_retry_on_401(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent.llm import client as llm_client
    from agent.llm.config import load_llm_config

    settings = _reload_settings(
        monkeypatch,
        MODEL_PROVIDER="gateway",
        LLM_GATEWAY_BASE_URL="https://gw.example",
        LLM_GATEWAY_API_KEY="sk-secret-value",
        LLM_MODEL_AUTHOR="sonnet-5-5-alias",
        LLM_MODEL_LIGHT="haiku-5-5-alias",
    )
    cfg = load_llm_config(settings)
    sleeps: list[float] = []

    def boom(req, timeout=120):  # noqa: ANN001
        raise llm_client.urllib.error.HTTPError(
            req.full_url, 401, "Nope", hdrs=None, fp=None
        )

    with pytest.raises(RuntimeError, match="401"):
        llm_client.chat_completions(
            cfg=cfg,
            model="sonnet-5-5-alias",
            system="s",
            user="u",
            sleep=lambda s: sleeps.append(s),
            urlopen=boom,
        )
    assert sleeps == []


def test_api_key_never_in_logs_or_exception(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from agent.llm import client as llm_client
    from agent.llm.config import load_llm_config

    secret = "sk-super-secret-do-not-leak"
    settings = _reload_settings(
        monkeypatch,
        MODEL_PROVIDER="gateway",
        LLM_GATEWAY_BASE_URL="https://gw.example",
        LLM_GATEWAY_API_KEY=secret,
        LLM_MODEL_AUTHOR="sonnet-5-5-alias",
        LLM_MODEL_LIGHT="haiku-5-5-alias",
    )
    cfg = load_llm_config(settings)

    def boom(req, timeout=120):  # noqa: ANN001
        raise llm_client.urllib.error.URLError(f"failed with {secret} in message")

    with caplog.at_level(logging.INFO):
        with pytest.raises(RuntimeError) as ei:
            llm_client.chat_completions(
                cfg=cfg,
                model="sonnet-5-5-alias",
                system="prompt-system-secret-text",
                user="prompt-user-secret-text",
                urlopen=boom,
                sleep=lambda _s: None,
            )
    assert secret not in str(ei.value)
    assert secret not in caplog.text
    assert "prompt-system-secret-text" not in caplog.text
    assert "prompt-user-secret-text" not in caplog.text


def test_secret_cache_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    from agent.llm import secrets as secrets_mod

    secrets_mod.clear_secret_cache()
    calls = {"n": 0}

    class FakeSM:
        def get_secret_value(self, SecretId: str):  # noqa: N803
            calls["n"] += 1
            return {"SecretString": json.dumps({"api_key": "cached-key"})}

    clock = {"t": 0.0}

    def now() -> float:
        return clock["t"]

    k1 = secrets_mod.resolve_api_key(
        api_key="",
        secret_arn="arn:aws:secretsmanager:us-east-1:1:secret:x",
        region="us-east-1",
        ttl_seconds=10,
        now=now,
        sm_client=FakeSM(),
    )
    clock["t"] = 5
    k2 = secrets_mod.resolve_api_key(
        api_key="",
        secret_arn="arn:aws:secretsmanager:us-east-1:1:secret:x",
        region="us-east-1",
        ttl_seconds=10,
        now=now,
        sm_client=FakeSM(),
    )
    clock["t"] = 15
    k3 = secrets_mod.resolve_api_key(
        api_key="",
        secret_arn="arn:aws:secretsmanager:us-east-1:1:secret:x",
        region="us-east-1",
        ttl_seconds=10,
        now=now,
        sm_client=FakeSM(),
    )
    assert k1 == k2 == k3 == "cached-key"
    assert calls["n"] == 2


def test_digest_aliases_accounts_no_arns() -> None:
    from agent.llm.digest import AccountAliaser, build_digest

    aliaser = AccountAliaser(["222222222222", "111111111111"])
    assert aliaser.alias("111111111111") == "A01"
    assert aliaser.resolve("A02") == "222222222222"

    slide_data = {
        "meta": {
            "customer": "Acme",
            "period_label": "2026-Q3",
            "accounts": ["111111111111", "222222222222"],
        },
        "cost": {
            "status": "ok",
            "facts": [
                {
                    "id": "cost.total",
                    "text": "Spend in 111111111111 was $10",
                    "severity": "info",
                }
            ],
            "data": {
                "by_account": {
                    "headers": ["Account", "Spend"],
                    "rows": [["111111111111", "10"], ["arn:aws:iam::1:role/x", "0"]],
                }
            },
            "profile": {"row_count": 2},
        },
    }
    digest = build_digest(slide_data, max_chars=8000)
    blob = json.dumps(digest)
    assert "111111111111" not in blob
    assert "arn:" not in blob.lower() or "arn:redacted" in blob.lower()
    assert "A01" in blob


def test_digest_size_bound_trims_facts() -> None:
    from agent.llm.digest import build_digest

    facts = [
        {"id": f"f{i}", "text": "x" * 200, "severity": "info" if i < 8 else "act"}
        for i in range(12)
    ]
    slide_data = {
        "meta": {"customer": "Acme", "accounts": []},
        "cost": {"status": "ok", "facts": facts, "data": {}, "profile": {}},
    }
    digest = build_digest(slide_data, max_chars=1500)
    assert len(json.dumps(digest)) <= 2000


def test_fake_gateway_records_calls() -> None:
    from agent.llm.fake import FakeGateway, minimal_deck_spec_dict
    from agent.llm.models import ModelRole

    gw = FakeGateway(json_responses=[minimal_deck_spec_dict()])
    out = gw.complete_json(role=ModelRole.AUTHOR, system="s", user="u")
    assert out["report_type"] == "sbr"
    assert len(gw.calls) == 1
