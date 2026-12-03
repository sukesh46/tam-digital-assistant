#!/usr/bin/env bash
# Thin wrapper around deploy/seed_registry.py (dry-run by default).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec python3 "$ROOT/deploy/seed_registry.py" "$@"
