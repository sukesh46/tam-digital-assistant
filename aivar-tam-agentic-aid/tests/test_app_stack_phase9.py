"""Phase 9 — COLLECT_*/LLM_* env, SFN timing, Bedrock grant still present."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "10-app.yaml"
DEPLOY = ROOT / "deploy" / "deploy.sh"


def _load_cfn(path: Path) -> dict:
    class CfnLoader(yaml.SafeLoader):
        pass

    def _construct(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.Node):
        if isinstance(node, yaml.ScalarNode):
            return {"Fn": tag_suffix, "Value": loader.construct_scalar(node)}
        if isinstance(node, yaml.SequenceNode):
            return {"Fn": tag_suffix, "Value": loader.construct_sequence(node)}
        return {"Fn": tag_suffix, "Value": loader.construct_mapping(node)}

    CfnLoader.add_multi_constructor("!", _construct)
    return yaml.load(path.read_text(encoding="utf-8"), Loader=CfnLoader)


def test_runtime_collect_and_llm_env() -> None:
    doc = _load_cfn(TEMPLATE)
    env = doc["Resources"]["AgentRuntime"]["Properties"]["EnvironmentVariables"]
    for key in (
        "COLLECT_GLOBAL_WORKERS",
        "COLLECT_PER_ACCOUNT_CONCURRENCY",
        "COLLECT_SERVICE_CE_CONCURRENCY",
        "COLLECT_SERVICE_SUPPORT_CONCURRENCY",
        "COLLECT_DEADLINE_SECONDS",
        "COLLECT_SFN_TASK_TIMEOUT_SECONDS",
        "COLLECT_SFN_TASK_ATTEMPTS",
        "COLLECT_MAX_PAGES",
        "LLM_GATEWAY_BASE_URL",
        "LLM_GATEWAY_SECRET_ARN",
        "LLM_MODEL_AUTHOR",
        "LLM_MODEL_LIGHT",
        "LLM_TIMEOUT_SECONDS",
        "LLM_MAX_ATTEMPTS",
        "LLM_DIGEST_MAX_CHARS",
        "LLM_PROMPT_VERSION",
        "DECK_AUTHORING_MODE",
        "MAX_ACCOUNTS_PER_JOB",
        "CROSS_ACCOUNT_MODE",
        "REGISTRY_TABLE",
    ):
        assert key in env, key


def test_api_llm_and_max_accounts_env() -> None:
    doc = _load_cfn(TEMPLATE)
    env = doc["Resources"]["ApiFunction"]["Properties"]["Environment"]["Variables"]
    assert "LLM_GATEWAY_BASE_URL" in env
    assert "MAX_ACCOUNTS_PER_JOB" in env
    assert "DECK_AUTHORING_MODE" in env


def test_sfn_timeout_and_attempts_parameterised() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    assert '"TimeoutSeconds": ${TaskTimeout}' in text
    assert '"MaxAttempts": ${TaskAttempts}' in text
    doc = _load_cfn(TEMPLATE)
    params = doc["Parameters"]
    assert params["CollectSfnTaskTimeoutSeconds"]["Default"] == 900
    assert params["CollectSfnTaskAttempts"]["Default"] == 3


def test_bedrock_model_grant_still_present_until_gateway_approved() -> None:
    """Propose-only: do not remove Sid BedrockModel until MODEL_PROVIDER=gateway only."""
    doc = _load_cfn(TEMPLATE)
    stmts = doc["Resources"]["RuntimeRole"]["Properties"]["Policies"][0][
        "PolicyDocument"
    ]["Statement"]
    bedrock = next(s for s in stmts if isinstance(s, dict) and s.get("Sid") == "BedrockModel")
    assert "bedrock:InvokeModel" in bedrock["Action"]


def test_deploy_sh_passes_phase9_parameters() -> None:
    src = DEPLOY.read_text(encoding="utf-8")
    for needle in (
        "LlmGatewayBaseUrl=",
        "LlmModelAuthor=",
        "DeckAuthoringMode=",
        "CollectSfnTaskTimeoutSeconds=",
        "CollectSfnTaskAttempts=",
        "MaxAccountsPerJob=",
        "CollectGlobalWorkers=",
    ):
        assert needle in src, needle
