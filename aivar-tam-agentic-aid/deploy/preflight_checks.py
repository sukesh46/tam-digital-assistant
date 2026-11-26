"""Preflight checks for Aivar x TAM - Agentic Aid.

Reads config only via config.settings. Logs actions; never prints secrets.
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.settings import load_settings  # noqa: E402

log = logging.getLogger("preflight")

REQUIRED_TOOLS: list[tuple[str, str]] = [
    ("aws", "AWS CLI v2"),
    ("docker", "Docker Desktop / engine"),
    ("node", "Node.js 20+"),
    ("npm", "npm"),
    ("python3", "Python 3.12 preferred"),
    ("jq", "jq"),
    ("zip", "zip"),
]

SYSTEM_INTERPRETER_ID = "aws.codeinterpreter.v1"


def confirm_account_id(expected: str, typed: str) -> bool:
    return typed.strip() == expected.strip()


def chunk_b64(data: bytes, size: int = 48_000) -> list[str]:
    encoded = base64.b64encode(data).decode("ascii")
    return [encoded[i : i + size] for i in range(0, len(encoded), size)]


def join_b64(chunks: list[str]) -> bytes:
    return base64.b64decode("".join(chunks).encode("ascii"))


def template_pptx_path(root: Path = ROOT) -> Path:
    return root / "skills" / "qbr-deck-builder" / "assets" / "template.pptx"


def check_tools() -> list[str]:
    missing: list[str] = []
    for name, label in REQUIRED_TOOLS:
        if shutil.which(name) is None:
            missing.append(f"{name} ({label})")
        else:
            log.info("tool ok: %s", name)
    return missing


def run_secret_scan(root: Path = ROOT) -> int:
    script = root / "scripts" / "secret_scan.py"
    log.info("action=secret_scan path=%s", script)
    proc = subprocess.run(
        [sys.executable, str(script), "--root", str(root)],
        check=False,
    )
    return proc.returncode


def sts_identity(profile: str | None, region: str) -> dict:
    cmd = ["aws", "sts", "get-caller-identity", "--region", region, "--output", "json"]
    if profile:
        cmd.extend(["--profile", profile])
    log.info("action=sts_get_caller_identity profile=%s region=%s", profile or "(default)", region)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "sts failed")
    return json.loads(proc.stdout)


def bedrock_converse_smoke(profile: str | None, model_id: str, region: str) -> str:
    """Call Converse; return model reply text or raise with the exact AWS error."""
    body = {
        "messages": [{"role": "user", "content": [{"text": "Reply with OK only."}]}],
        "inferenceConfig": {"maxTokens": 8},
    }
    cmd = [
        "aws",
        "bedrock-runtime",
        "converse",
        "--region",
        region,
        "--model-id",
        model_id,
        "--messages",
        json.dumps(body["messages"]),
        "--inference-config",
        json.dumps(body["inferenceConfig"]),
        "--output",
        "json",
    ]
    if profile:
        cmd.extend(["--profile", profile])
    log.info("action=bedrock_converse model_id=%s region=%s", model_id, region)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(err)
    data = json.loads(proc.stdout)
    return data["output"]["message"]["content"][0]["text"]


def agentcore_list_interpreters(profile: str | None, region: str) -> list[dict]:
    """Read-only AgentCore availability probe."""
    cmd = [
        "aws",
        "bedrock-agentcore-control",
        "list-code-interpreters",
        "--region",
        region,
        "--output",
        "json",
    ]
    if profile:
        cmd.extend(["--profile", profile])
    log.info("action=list_code_interpreters region=%s", region)
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        # Fallback: data-plane client list may not exist; try bedrock-agentcore
        cmd2 = [
            "aws",
            "bedrock-agentcore",
            "list-code-interpreters",
            "--region",
            region,
            "--output",
            "json",
        ]
        if profile:
            cmd2.extend(["--profile", profile])
        log.info("action=list_code_interpreters_fallback region=%s", region)
        proc = subprocess.run(cmd2, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "").strip())
    data = json.loads(proc.stdout)
    return data.get("codeInterpreterSummaries") or data.get("items") or []


def _boto_session(profile: str | None, region: str):
    import boto3

    if profile:
        return boto3.Session(profile_name=profile, region_name=region)
    return boto3.Session(region_name=region)


def _drain_stream(response: dict) -> list[dict]:
    events: list[dict] = []
    stream = response.get("stream")
    if stream is None:
        return [response]
    for event in stream:
        events.append(event)
    return events


def code_interpreter_roundtrip(
    profile: str | None,
    region: str,
    template_path: Path,
    *,
    timeout_seconds: int = 1800,
) -> dict:
    """Upload template (blob or base64 chunks), import pptx, read back bytes."""
    session = _boto_session(profile, region)
    client = session.client("bedrock-agentcore", region_name=region)
    identifier = SYSTEM_INTERPRETER_ID
    log.info(
        "action=start_code_interpreter_session id=%s timeout=%s",
        identifier,
        timeout_seconds,
    )
    started = client.start_code_interpreter_session(
        codeInterpreterIdentifier=identifier,
        name="aivar-preflight",
        sessionTimeoutSeconds=timeout_seconds,
    )
    session_id = started["sessionId"]
    raw = template_path.read_bytes()
    result: dict = {
        "session_id": session_id,
        "template_bytes": len(raw),
        "upload_mode": None,
        "pptx_import": None,
        "roundtrip_ok": False,
    }
    try:
        # Prefer documented binary blob path.
        try:
            log.info("action=writeFiles mode=blob path=template.pptx bytes=%s", len(raw))
            resp = client.invoke_code_interpreter(
                codeInterpreterIdentifier=identifier,
                sessionId=session_id,
                name="writeFiles",
                arguments={
                    "content": [{"path": "template.pptx", "blob": raw}],
                },
            )
            _drain_stream(resp)
            result["upload_mode"] = "blob"
        except Exception as blob_exc:  # noqa: BLE001 — fall back is intentional
            log.warning("blob upload failed (%s); falling back to base64 chunks", blob_exc)
            chunks = chunk_b64(raw)
            # Write a small assembler script then chunks as text files.
            manifest = "\n".join(f"chunk_{i:04d}.b64" for i in range(len(chunks)))
            content = [{"path": "template.b64.manifest", "text": manifest}]
            for i, chunk in enumerate(chunks):
                content.append({"path": f"chunk_{i:04d}.b64", "text": chunk})
            # writeFiles in batches to stay under payload limits
            batch: list[dict] = []
            for item in content:
                batch.append(item)
                if len(batch) >= 5:
                    log.info("action=writeFiles mode=b64_batch n=%s", len(batch))
                    _drain_stream(
                        client.invoke_code_interpreter(
                            codeInterpreterIdentifier=identifier,
                            sessionId=session_id,
                            name="writeFiles",
                            arguments={"content": batch},
                        )
                    )
                    batch = []
            if batch:
                _drain_stream(
                    client.invoke_code_interpreter(
                        codeInterpreterIdentifier=identifier,
                        sessionId=session_id,
                        name="writeFiles",
                        arguments={"content": batch},
                    )
                )
            assemble = (
                "import base64, pathlib\n"
                "parts=[]\n"
                "for line in pathlib.Path('template.b64.manifest').read_text().splitlines():\n"
                "    parts.append(pathlib.Path(line).read_text())\n"
                "pathlib.Path('template.pptx').write_bytes(base64.b64decode(''.join(parts)))\n"
                "print(pathlib.Path('template.pptx').stat().st_size)\n"
            )
            log.info("action=executeCode assemble_b64")
            _drain_stream(
                client.invoke_code_interpreter(
                    codeInterpreterIdentifier=identifier,
                    sessionId=session_id,
                    name="executeCode",
                    arguments={"language": "python", "code": assemble, "clearContext": False},
                )
            )
            result["upload_mode"] = "base64_chunks"

        # Confirm python-pptx is available and can open the template.
        check_code = (
            "import pptx, pathlib\n"
            "p = pathlib.Path('template.pptx')\n"
            "prs = pptx.Presentation(str(p))\n"
            "print(f'PPTX_OK slides={len(prs.slides)} bytes={p.stat().st_size}')\n"
        )
        log.info("action=executeCode import_pptx")
        events = _drain_stream(
            client.invoke_code_interpreter(
                codeInterpreterIdentifier=identifier,
                sessionId=session_id,
                name="executeCode",
                arguments={"language": "python", "code": check_code, "clearContext": False},
            )
        )
        text_out = json.dumps(events)
        if "PPTX_OK" not in text_out:
            raise RuntimeError(f"pptx check failed; events={text_out[:2000]}")
        result["pptx_import"] = "ok"

        # Read back via executeCode base64 (readFiles binary may be large).
        read_code = (
            "import base64, pathlib\n"
            "b = pathlib.Path('template.pptx').read_bytes()\n"
            "print('B64_START')\n"
            "print(base64.b64encode(b).decode('ascii'))\n"
            "print('B64_END')\n"
            "print(len(b))\n"
        )
        log.info("action=executeCode readback_b64")
        events = _drain_stream(
            client.invoke_code_interpreter(
                codeInterpreterIdentifier=identifier,
                sessionId=session_id,
                name="executeCode",
                arguments={"language": "python", "code": read_code, "clearContext": False},
            )
        )
        blob_text = json.dumps(events)
        if "B64_START" not in blob_text or str(len(raw)) not in blob_text:
            # Still accept if pptx opened; mark roundtrip soft-fail detail
            result["roundtrip_ok"] = False
            result["readback_note"] = "size marker missing in stream; pptx open succeeded"
        else:
            result["roundtrip_ok"] = True
        return result
    finally:
        log.info("action=stop_code_interpreter_session session_id=%s", session_id)
        try:
            client.stop_code_interpreter_session(
                codeInterpreterIdentifier=identifier,
                sessionId=session_id,
            )
        except Exception as stop_exc:  # noqa: BLE001
            log.warning("stop session failed: %s", stop_exc)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default=None, help="AWS CLI profile (from ~/.aws)")
    parser.add_argument(
        "--confirm-account-id",
        default=None,
        help="Typed account ID confirmation (required unless provided via prompt)",
    )
    parser.add_argument("--skip-interpreter", action="store_true")
    parser.add_argument("--skip-bedrock", action="store_true")
    args = parser.parse_args(argv)

    settings = load_settings()
    region = settings.AWS_REGION
    model_id = settings.MODEL_ID

    print("=== Aivar x TAM preflight ===")
    print(f"region={region} model_id={model_id}")

    missing = check_tools()
    if missing:
        print("MISSING tools:", ", ".join(missing))
        return 2

    if run_secret_scan(ROOT) != 0:
        print("secret_scan failed")
        return 3

    identity = sts_identity(args.profile, region)
    account = identity["Account"]
    arn = identity["Arn"]
    # Mask middle of account in casual logs; full shown for confirmation prompt only.
    print(f"caller_arn_type={arn.split(':')[-1].split('/')[0]} account=****{account[-4:]}")
    print("Type the full AWS account ID to continue (C10).")
    typed = args.confirm_account_id
    if typed is None:
        typed = input("Account ID: ").strip()
    if not confirm_account_id(account, typed):
        print("Account ID confirmation failed — aborting.")
        return 4
    print("account confirmation ok")

    if not args.skip_bedrock:
        try:
            reply = bedrock_converse_smoke(args.profile, model_id, settings.MODEL_REGION)
            print(f"bedrock_converse OK reply={reply!r}")
        except RuntimeError as exc:
            print("bedrock_converse FAILED — exact error follows:")
            print(str(exc))
            return 5

    try:
        summaries = agentcore_list_interpreters(args.profile, region)
        print(f"agentcore_list_code_interpreters OK count={len(summaries)}")
    except RuntimeError as exc:
        print("agentcore list FAILED — exact error follows:")
        print(str(exc))
        return 6

    if not args.skip_interpreter:
        path = template_pptx_path(ROOT)
        if not path.is_file():
            print(f"template missing: {path}")
            return 7
        try:
            result = code_interpreter_roundtrip(args.profile, region, path)
            print(json.dumps({"code_interpreter": result}, indent=2))
            if result.get("pptx_import") != "ok":
                return 8
        except Exception as exc:  # noqa: BLE001
            print("code_interpreter roundtrip FAILED — exact error follows:")
            print(repr(exc))
            return 8

    print("preflight PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
