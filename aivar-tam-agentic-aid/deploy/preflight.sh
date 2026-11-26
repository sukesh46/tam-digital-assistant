#!/usr/bin/env bash
# Preflight for Aivar x TAM - Agentic Aid (Phase 2).
# Uses AWS CLI profile from the environment (e.g. export AWS_PROFILE=default).
# Never embeds access keys. Mutating deploy steps are NOT in this script.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Prefer local / parent venv so boto3 is available (system python3 often is bare).
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
elif [[ -x "$ROOT/../.venv/bin/python" ]]; then
  PYTHON="$ROOT/../.venv/bin/python"
else
  PYTHON="$(command -v python3)"
fi
echo "==> python=$PYTHON"

echo "==> secret_scan"
"$PYTHON" "$ROOT/scripts/secret_scan.py" --root "$ROOT"

PROFILE_ARGS=()
if [[ -n "${AWS_PROFILE:-}" ]]; then
  PROFILE_ARGS+=(--profile "$AWS_PROFILE")
  echo "==> using AWS_PROFILE=${AWS_PROFILE}"
else
  echo "==> AWS_PROFILE unset; aws CLI default chain will be used"
fi

CONFIRM_ARGS=()
if [[ -n "${CONFIRM_ACCOUNT_ID:-}" ]]; then
  CONFIRM_ARGS+=(--confirm-account-id "$CONFIRM_ACCOUNT_ID")
fi

EXTRA_ARGS=()
if [[ "${SKIP_INTERPRETER:-0}" == "1" ]]; then
  EXTRA_ARGS+=(--skip-interpreter)
fi
if [[ "${SKIP_BEDROCK:-0}" == "1" ]]; then
  EXTRA_ARGS+=(--skip-bedrock)
fi

echo "==> preflight_checks"
"$PYTHON" "$ROOT/deploy/preflight_checks.py" \
  ${PROFILE_ARGS[@]+"${PROFILE_ARGS[@]}"} \
  ${CONFIRM_ARGS[@]+"${CONFIRM_ARGS[@]}"} \
  ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}
