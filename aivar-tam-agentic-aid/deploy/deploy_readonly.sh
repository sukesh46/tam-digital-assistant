#!/usr/bin/env bash
# Deploy Phase 4 read-only role stack. Mutating — requires typed account ID + yes.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -x "$ROOT/../.venv/bin/python" ]]; then
  PYTHON="$ROOT/../.venv/bin/python"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
else
  PYTHON="$(command -v python3)"
fi

"$PYTHON" "$ROOT/scripts/secret_scan.py" --root "$ROOT"

PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
STACK_NAME="${PREFIX}-readonly"

echo "==> sts get-caller-identity (profile=${PROFILE})"
IDENTITY="$(aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" --output json)"
ACCOUNT="$(echo "$IDENTITY" | jq -r .Account)"
ARN="$(echo "$IDENTITY" | jq -r .Arn)"
echo "caller=${ARN}"
echo "account=****${ACCOUNT: -4}"
echo "Will CREATE/UPDATE CloudFormation stack: ${STACK_NAME} in ${REGION}"
echo "Template: infra/05-readonly.yaml (IAM role ${PREFIX}-readonly)"

if [[ "${CONFIRM_ACCOUNT_ID:-}" != "$ACCOUNT" ]]; then
  read -r -p "Type the full AWS account ID to proceed: " TYPED
  if [[ "$TYPED" != "$ACCOUNT" ]]; then
    echo "Account confirmation failed — aborting."
    exit 4
  fi
fi

if [[ "${YES:-0}" != "1" ]]; then
  read -r -p "Proceed with deploy? (yes/no): " ANS
  if [[ "$ANS" != "yes" ]]; then
    echo "Aborted."
    exit 5
  fi
fi

echo "==> cloudformation deploy ${STACK_NAME}"
aws cloudformation deploy \
  --profile "$PROFILE" \
  --region "$REGION" \
  --stack-name "$STACK_NAME" \
  --template-file "$ROOT/infra/05-readonly.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides "PrefixName=${PREFIX}" "OwnerTag=Sukesh" "RoleName=${PREFIX}-readonly"

aws cloudformation describe-stacks \
  --profile "$PROFILE" \
  --region "$REGION" \
  --stack-name "$STACK_NAME" \
  --query 'Stacks[0].Outputs' \
  --output table

echo "deploy_readonly DONE"
