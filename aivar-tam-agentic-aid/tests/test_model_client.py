"""AI-gateway client unit tests (no live network). The gateway is the only LLM path."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_KEYS = (
    "AWS_REGION",
    "LLM_GATEWAY_BASE_URL",
    "LLM_GATEWAY_API_KEY",
    "SKILL_MODE",
    "CODE_PROTOCOL",
    "EXECUTION_MODE",
    "DECK_PREFER_FALLBACK",
    "DECK_AUTHORING_MODE",
)


def _reload_settings(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_mod

    importlib.reload(settings_mod)
    return settings_mod.load_settings()


def test_extract_chat_completion_text_string() -> None:
    from agent.llm.client import extract_chat_completion_text

    text = extract_chat_completion_text(
        {"choices": [{"message": {"content": "```python\nprint(1)\n```"}}]}
    )
    assert "print(1)" in text


def test_extract_chat_completion_text_blocks() -> None:
    from agent.llm.client import extract_chat_completion_text

    text = extract_chat_completion_text(
        {
            "choices": [
                {
                    "message": {
                        "content": [
                            {"type": "text", "text": "hello "},
                            {"type": "text", "text": "world"},
                        ]
                    }
                }
            ]
        }
    )
    assert text == "hello world"


def test_extract_chat_completion_text_empty_raises() -> None:
    from agent.llm.client import extract_chat_completion_text

    with pytest.raises(RuntimeError, match="no choices"):
        extract_chat_completion_text({"choices": []})


def test_gateway_fenced_posts_openai_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.llm import client as llm_client

    settings = _reload_settings(
        monkeypatch,
        LLM_GATEWAY_BASE_URL="https://gateway.example",
        LLM_MODEL_AUTHOR="claude-sonnet-5-5",
        LLM_MODEL_LIGHT="claude-haiku-5-5",
        LLM_GATEWAY_API_KEY="sk-test-not-real",
    )

    captured: dict[str, Any] = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return json.dumps(
                {
                    "choices": [
                        {
                            "message": {
                                "content": "```python\nadd_kpi_row(s, [('A','1')])\n```"
                            }
                        }
                    ]
                }
            ).encode("utf-8")

    def fake_urlopen(req, timeout=60):  # noqa: ANN001
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _Resp()

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", fake_urlopen)
    out = llm_client.generate_fenced_python(
        system="sys",
        user="user",
        settings=settings,
    )
    assert "add_kpi_row" in out
    assert captured["url"] == "https://gateway.example/chat/completions"
    assert captured["body"]["model"] == "claude-sonnet-5-5"
    assert captured["body"]["messages"][0]["role"] == "system"
    assert captured["auth"] == "Bearer sk-test-not-real"


def test_unconfigured_gateway_fails_fast_without_a_network_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.llm import client as llm_client

    settings = _reload_settings(monkeypatch, LLM_MODEL_AUTHOR="claude-sonnet-5-5")

    def boom(*_a, **_k):  # noqa: ANN002, ANN003
        raise AssertionError("must not call the network")

    monkeypatch.setattr(llm_client.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError, match="LLM_GATEWAY_BASE_URL"):
        llm_client.generate_fenced_python(system="s", user="u", settings=settings)


def test_no_other_provider_code_remains() -> None:
    from agent.llm import client as llm_client

    assert not hasattr(llm_client, "_bedrock_fenced")
    assert not hasattr(llm_client, "resolve_litellm_api_key")
