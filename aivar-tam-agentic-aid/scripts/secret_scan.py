#!/usr/bin/env python3
"""Fail closed if credential-like strings appear under the project tree.

Deploy scripts must refuse to run when this exits non-zero.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "out",
}

SKIP_SUFFIXES = {
    ".pptx",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".pyc",
    ".zip",
}

# Real-looking access key IDs (exclude obvious test fakes like AKIAFAKE...)
AKIA_RE = re.compile(r"\bAKIA(?!FAKE)[0-9A-Z]{16}\b")
ACCESS_KEY_ASSIGN_RE = re.compile(
    r"\bAWS_ACCESS_KEY_ID\s*=\s*['\"]?(?!placeholder|changeme|your_|<)([A-Z0-9]{16,})"
)
SECRET_ASSIGN_RE = re.compile(
    r"\bAWS_SECRET_ACCESS_KEY\s*=\s*['\"]?(?!placeholder|changeme|your_|<)\S+"
)
PRIVATE_KEY_RE = re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----")

ALLOWLIST_NAMES = {".env.example"}


def iter_files(root: Path):
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        if path.name in ALLOWLIST_NAMES:
            continue
        yield path


def scan_text(rel: str, text: str) -> list[str]:
    hits: list[str] = []
    if AKIA_RE.search(text):
        hits.append(f"{rel}: AKIA* access-key pattern")
    if ACCESS_KEY_ASSIGN_RE.search(text):
        hits.append(f"{rel}: AWS_ACCESS_KEY_ID assignment")
    if SECRET_ASSIGN_RE.search(text):
        hits.append(f"{rel}: AWS_SECRET_ACCESS_KEY assignment")
    if PRIVATE_KEY_RE.search(text):
        hits.append(f"{rel}: private key block")
    return hits


def scan(root: Path) -> list[str]:
    findings: list[str] = []
    for path in iter_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            findings.append(f"{path}: unreadable ({exc})")
            continue
        rel = path.relative_to(root).as_posix()
        findings.extend(scan_text(rel, text))
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Project root to scan",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    findings = scan(root)
    if findings:
        print("secret_scan FAILED:", file=sys.stderr)
        for line in findings:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(f"secret_scan OK ({root})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
