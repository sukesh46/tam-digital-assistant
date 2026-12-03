"""AgentCore Code Interpreter session helpers (template + helpers + execute)."""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from typing import Any

from config.settings import load_settings

log = logging.getLogger(__name__)

SYSTEM_INTERPRETER_ID = "aws.codeinterpreter.v1"


def chunk_b64(data: bytes, size: int = 48_000) -> list[str]:
    encoded = base64.b64encode(data).decode("ascii")
    return [encoded[i : i + size] for i in range(0, len(encoded), size)]


class InterpreterSession:
    def __init__(self, *, profile: str | None = None, region: str | None = None) -> None:
        settings = load_settings()
        self.region = region or settings.AWS_REGION
        self.profile = profile
        self.identifier = SYSTEM_INTERPRETER_ID
        self.session_id: str | None = None
        self._client = None

    def _client_ready(self):
        if self._client is None:
            import boto3

            if self.profile:
                session = boto3.Session(profile_name=self.profile, region_name=self.region)
            else:
                session = boto3.Session(region_name=self.region)
            self._client = session.client("bedrock-agentcore", region_name=self.region)
        return self._client

    def start(self, *, timeout_seconds: int = 1800) -> str:
        client = self._client_ready()
        log.info("action=start_code_interpreter_session timeout=%s", timeout_seconds)
        resp = client.start_code_interpreter_session(
            codeInterpreterIdentifier=self.identifier,
            name="aivar-deck-build",
            sessionTimeoutSeconds=timeout_seconds,
        )
        self.session_id = resp["sessionId"]
        return self.session_id

    def stop(self) -> None:
        if not self.session_id:
            return
        log.info("action=stop_code_interpreter_session")
        try:
            self._client_ready().stop_code_interpreter_session(
                codeInterpreterIdentifier=self.identifier,
                sessionId=self.session_id,
            )
        finally:
            self.session_id = None

    def _invoke(self, name: str, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        assert self.session_id, "session not started"
        resp = self._client_ready().invoke_code_interpreter(
            codeInterpreterIdentifier=self.identifier,
            sessionId=self.session_id,
            name=name,
            arguments=arguments,
        )
        events: list[dict[str, Any]] = []
        stream = resp.get("stream")
        if stream is None:
            return [resp]
        for event in stream:
            events.append(event)
        return events

    def execute(self, code: str, *, clear_context: bool = False) -> str:
        events = self._invoke(
            "executeCode",
            {"language": "python", "code": code, "clearContext": clear_context},
        )
        return json.dumps(events)

    def put_binary(self, path: str, data: bytes) -> str:
        """Upload binary via blob, else base64 chunk assemble."""
        try:
            log.info("action=writeFiles blob path=%s bytes=%s", path, len(data))
            self._invoke("writeFiles", {"content": [{"path": path, "blob": data}]})
            return "blob"
        except Exception as exc:  # noqa: BLE001
            log.warning("blob upload failed (%s); using base64 chunks", exc)
            chunks = chunk_b64(data)
            batch: list[dict[str, Any]] = [
                {
                    "path": f"{path}.manifest",
                    "text": "\n".join(f"{path}.c{i:04d}" for i in range(len(chunks))),
                }
            ]
            for i, chunk in enumerate(chunks):
                batch.append({"path": f"{path}.c{i:04d}", "text": chunk})
                if len(batch) >= 5:
                    self._invoke("writeFiles", {"content": batch})
                    batch = []
            if batch:
                self._invoke("writeFiles", {"content": batch})
            manifest = f"{path}.manifest"
            assemble = (
                "import base64, pathlib\n"
                "parts=[]\n"
                f"for line in pathlib.Path({manifest!r}).read_text().splitlines():\n"
                "    parts.append(pathlib.Path(line).read_text())\n"
                f"pathlib.Path({path!r}).write_bytes(base64.b64decode(''.join(parts)))\n"
                f"print(pathlib.Path({path!r}).stat().st_size)\n"
            )
            self.execute(assemble)
            return "base64_chunks"

    def put_text(self, path: str, text: str) -> None:
        self._invoke("writeFiles", {"content": [{"path": path, "text": text}]})

    def get_binary(self, path: str) -> bytes:
        code = (
            "import base64, pathlib\n"
            f"b = pathlib.Path({path!r}).read_bytes()\n"
            "print('B64_START')\n"
            "print(base64.b64encode(b).decode('ascii'))\n"
            "print('B64_END')\n"
            "print(len(b))\n"
        )
        raw = self.execute(code)
        # Extract between markers in the event JSON text
        if "B64_START" not in raw or "B64_END" not in raw:
            raise RuntimeError(f"readback missing markers: {raw[:500]}")
        # Best-effort: find longest base64-looking segment between markers
        start = raw.find("B64_START")
        end = raw.find("B64_END", start)
        segment = raw[start:end]
        # Pull quoted strings / plain lines that look like b64
        candidates = []
        for part in segment.replace("\\n", "\n").split("\n"):
            p = part.strip().strip('"').strip("'")
            if len(p) > 100 and all(c.isalnum() or c in "+/=\n" for c in p[:200]):
                candidates.append(p.replace("\n", ""))
        if not candidates:
            # Fallback: regex-like scan for long alnum runs
            import re

            found = re.findall(r"[A-Za-z0-9+/]{200,}={0,2}", raw)
            if not found:
                raise RuntimeError("could not extract base64 payload")
            payload = max(found, key=len)
        else:
            payload = max(candidates, key=len)
        return base64.b64decode(payload)


def upload_build_inputs(
    session: InterpreterSession,
    *,
    template_path: Path,
    helpers_path: Path,
    slide_data: dict[str, Any],
    deck_spec: dict[str, Any] | None = None,
    render_spec_path: Path | None = None,
) -> None:
    session.put_binary("template.pptx", template_path.read_bytes())
    session.put_text("build_helpers.py", helpers_path.read_text(encoding="utf-8"))
    session.put_text("data/slide_data.json", json.dumps(slide_data, default=str))
    if deck_spec is not None:
        session.put_text("deck_spec.json", json.dumps(deck_spec, default=str))
    if render_spec_path is not None and render_spec_path.exists():
        session.put_text(
            "render_spec.py", render_spec_path.read_text(encoding="utf-8")
        )
    # Ensure data dir exists via execute if writeFiles didn't create parents
    session.execute(
        "import pathlib, json\n"
        "pathlib.Path('data').mkdir(exist_ok=True)\n"
        "print('ready', pathlib.Path('template.pptx').exists(), "
        "pathlib.Path('build_helpers.py').exists())\n"
    )


# Exact files the Code Interpreter harness must upload for the spec path.
SPEC_PATH_UPLOAD_NAMES = (
    "template.pptx",
    "build_helpers.py",
    "data/slide_data.json",
    "deck_spec.json",
    "render_spec.py",
)
