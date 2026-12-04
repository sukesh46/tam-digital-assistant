#!/usr/bin/env bash
# Idempotent full deploy (section 12). Prints each mutating step; asks Proceed? unless --yes / YES=1.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

YES_FLAG=0
SKIP_PREFLIGHT=0
SKIP_SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --yes|-y) YES_FLAG=1 ;;
    --skip-preflight) SKIP_PREFLIGHT=1 ;;
    --skip-smoke) SKIP_SMOKE=1 ;;
    --help|-h)
      echo "Usage: deploy.sh [--yes] [--skip-preflight] [--skip-smoke]"
      exit 0
      ;;
  esac
done
[[ "${YES:-0}" == "1" ]] && YES_FLAG=1

if [[ -x "$ROOT/../.venv/bin/python" ]]; then PYTHON="$ROOT/../.venv/bin/python"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then PYTHON="$ROOT/.venv/bin/python"
else PYTHON=python3; fi

PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-$([[ "${MEMBER_MODE:-0}" == "1" ]] && echo us-east-1 || echo ap-south-1)}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
TAG="${IMAGE_TAG:-$(date +%Y%m%d%H%M%S)}"
# MEMBER_MODE=1: deploying into a customer member account. Skips the personal-account
# operator user/role (05-readonly) and the portfolio seed; the review role
# (AivarTAM-ReadOnly-Review) is created in the account by the customer's admin
# from infra/20-customer-readonly.yaml, and accounts are added with seed_registry.sh.
MEMBER_MODE="${MEMBER_MODE:-0}"
# Review role the runtime assumes, and the ExternalId switch (off | external_id).
READONLY_ROLE_NAME="${READONLY_ROLE_NAME:-$([[ "$MEMBER_MODE" == "1" ]] && echo AivarTAM-ReadOnly-Review || echo "${PREFIX}-readonly")}"
CROSS_ACCOUNT_MODE="${CROSS_ACCOUNT_MODE:-off}"
EXTERNAL_ID_PARAM_PREFIX="${EXTERNAL_ID_PARAM_PREFIX:-/aivar-tam-aid/external-id}"
# The AI gateway is the only LLM path. Values stay placeholders until supplied; with
# DECK_PREFER_FALLBACK=1 (default) no model call is made. The key lives in Secrets Manager.
LLM_GATEWAY_BASE_URL="${LLM_GATEWAY_BASE_URL:-https://PLACEHOLDER-ai-gateway.example}"
LLM_GATEWAY_SECRET_ARN="${LLM_GATEWAY_SECRET_ARN:-}"
LLM_MODEL_AUTHOR="${LLM_MODEL_AUTHOR:-PLACEHOLDER_SONNET_5_5}"
LLM_MODEL_LIGHT="${LLM_MODEL_LIGHT:-PLACEHOLDER_HAIKU_5_5}"
LLM_TIMEOUT_SECONDS="${LLM_TIMEOUT_SECONDS:-60}"
LLM_MAX_ATTEMPTS="${LLM_MAX_ATTEMPTS:-3}"
LLM_BUILD_BUDGET_SECONDS="${LLM_BUILD_BUDGET_SECONDS:-300}"
LLM_DIGEST_MAX_CHARS="${LLM_DIGEST_MAX_CHARS:-12000}"
LLM_PROMPT_VERSION="${LLM_PROMPT_VERSION:-2026-12-05.1}"
DECK_AUTHORING_MODE="${DECK_AUTHORING_MODE:-snippets}"
CODE_PROTOCOL="${CODE_PROTOCOL:-fenced}"
DECK_PREFER_FALLBACK="${DECK_PREFER_FALLBACK:-1}"
COLLECT_GLOBAL_WORKERS="${COLLECT_GLOBAL_WORKERS:-6}"
COLLECT_PER_ACCOUNT_CONCURRENCY="${COLLECT_PER_ACCOUNT_CONCURRENCY:-4}"
COLLECT_SERVICE_CE_CONCURRENCY="${COLLECT_SERVICE_CE_CONCURRENCY:-2}"
COLLECT_SERVICE_SUPPORT_CONCURRENCY="${COLLECT_SERVICE_SUPPORT_CONCURRENCY:-2}"
COLLECT_DEADLINE_SECONDS="${COLLECT_DEADLINE_SECONDS:-600}"
COLLECT_SFN_TASK_TIMEOUT_SECONDS="${COLLECT_SFN_TASK_TIMEOUT_SECONDS:-900}"
COLLECT_SFN_TASK_ATTEMPTS="${COLLECT_SFN_TASK_ATTEMPTS:-3}"
COLLECT_MAX_PAGES="${COLLECT_MAX_PAGES:-100}"
MAX_ACCOUNTS_PER_JOB="${MAX_ACCOUNTS_PER_JOB:-60}"

prompt() {
  local msg="$1"
  echo ""
  echo "==> $msg"
  if [[ "$YES_FLAG" == "1" ]]; then
    echo "    (auto-yes)"
    return 0
  fi
  read -r -p "Proceed? (yes/no): " ANS
  [[ "$ANS" == "yes" ]] || { echo "aborted"; exit 5; }
}

echo "deploy.sh profile=$PROFILE region=$REGION prefix=$PREFIX"
ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --query Account --output text)"
echo "account=****${ACCOUNT: -4}"

if [[ "${CONFIRM_ACCOUNT_ID:-}" != "$ACCOUNT" ]]; then
  read -r -p "Type full account ID: " TYPED
  [[ "$TYPED" == "$ACCOUNT" ]] || { echo "account mismatch; abort"; exit 4; }
else
  echo "CONFIRM_ACCOUNT_ID matches"
fi

if [[ "$SKIP_PREFLIGHT" != "1" ]]; then
  prompt "0. preflight.sh (tools, Bedrock, AgentCore, secret scan)"
  CONFIRM_ACCOUNT_ID="$ACCOUNT" AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
    bash "$ROOT/deploy/preflight.sh"
else
  echo "==> secret_scan (preflight skipped)"
  "$PYTHON" "$ROOT/scripts/secret_scan.py" --root "$ROOT"
fi

prompt "1. Deploy infra/00-base.yaml"
aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-base" \
  --template-file "$ROOT/infra/00-base.yaml" \
  --parameter-overrides "PrefixName=${PREFIX}" "OwnerTag=Sukesh"

if [[ "$MEMBER_MODE" != "1" ]]; then
prompt "1b. Deploy infra/05-readonly.yaml"
  aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
    --stack-name "${PREFIX}-readonly" \
    --template-file "$ROOT/infra/05-readonly.yaml" \
    --capabilities CAPABILITY_NAMED_IAM \
    --parameter-overrides "PrefixName=${PREFIX}" "OwnerTag=Sukesh" "RoleName=${PREFIX}-readonly"
fi

ECR_URI="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-base" --query "Stacks[0].Outputs[?OutputKey=='EcrRepositoryUri'].OutputValue" --output text)"
ARTIFACTS="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-base" --query "Stacks[0].Outputs[?OutputKey=='ArtifactsBucketName'].OutputValue" --output text)"
IMAGE="${ECR_URI}:${TAG}"

prompt "2. docker buildx arm64 push ${IMAGE}"
aws ecr get-login-password --profile "$PROFILE" --region "$REGION" \
  | docker login --username AWS --password-stdin "${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
docker buildx build --platform linux/arm64 -f "$ROOT/agent/Dockerfile" -t "$IMAGE" --push "$ROOT"

prompt "3. Zip and upload API Lambda package"
mkdir -p "$ROOT/out"
STAGE="$(mktemp -d)"
cp -R "$ROOT/backend" "$STAGE/backend"
cp -R "$ROOT/config" "$STAGE/config"
API_KEY="lambda/api-${TAG}.zip"
DISPATCHER_KEY="lambda/dispatcher-${TAG}.zip"
( cd "$STAGE" && zip -qr "$ROOT/out/api.zip" backend config )
# Dispatcher shares backend.dispatcher + minimal config import surface.
cp "$ROOT/out/api.zip" "$ROOT/out/dispatcher.zip"
rm -rf "$STAGE"
aws s3 cp "$ROOT/out/api.zip" "s3://${ARTIFACTS}/${API_KEY}" --profile "$PROFILE" --region "$REGION"
aws s3 cp "$ROOT/out/dispatcher.zip" "s3://${ARTIFACTS}/${DISPATCHER_KEY}" --profile "$PROFILE" --region "$REGION"

prompt "4. Deploy infra/10-app.yaml"
aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" \
  --template-file "$ROOT/infra/10-app.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    "PrefixName=${PREFIX}" "OwnerTag=Sukesh" \
    "AgentImageUri=${IMAGE}" "ArtifactsBucket=${ARTIFACTS}" \
    "ApiLambdaKey=${API_KEY}" \
    "DispatcherLambdaKey=${DISPATCHER_KEY}" \
    "CrossAccountMode=${CROSS_ACCOUNT_MODE}" \
    "ReadonlyRoleName=${READONLY_ROLE_NAME}" \
    "ExternalIdParamPrefix=${EXTERNAL_ID_PARAM_PREFIX}" \
    "LlmGatewayBaseUrl=${LLM_GATEWAY_BASE_URL}" \
    "LlmGatewaySecretArn=${LLM_GATEWAY_SECRET_ARN}" \
    "LlmModelAuthor=${LLM_MODEL_AUTHOR}" \
    "LlmModelLight=${LLM_MODEL_LIGHT}" \
    "LlmTimeoutSeconds=${LLM_TIMEOUT_SECONDS}" \
    "LlmMaxAttempts=${LLM_MAX_ATTEMPTS}" \
    "LlmBuildBudgetSeconds=${LLM_BUILD_BUDGET_SECONDS}" \
    "LlmDigestMaxChars=${LLM_DIGEST_MAX_CHARS}" \
    "LlmPromptVersion=${LLM_PROMPT_VERSION}" \
    "DeckAuthoringMode=${DECK_AUTHORING_MODE}" \
    "CodeProtocol=${CODE_PROTOCOL}" "DeckPreferFallback=${DECK_PREFER_FALLBACK}" \
    "ExecutionMode=${EXECUTION_MODE:-threads}" \
    "CollectGlobalWorkers=${COLLECT_GLOBAL_WORKERS}" \
    "CollectPerAccountConcurrency=${COLLECT_PER_ACCOUNT_CONCURRENCY}" \
    "CollectServiceCeConcurrency=${COLLECT_SERVICE_CE_CONCURRENCY}" \
    "CollectServiceSupportConcurrency=${COLLECT_SERVICE_SUPPORT_CONCURRENCY}" \
    "CollectDeadlineSeconds=${COLLECT_DEADLINE_SECONDS}" \
    "CollectSfnTaskTimeoutSeconds=${COLLECT_SFN_TASK_TIMEOUT_SECONDS}" \
    "CollectSfnTaskAttempts=${COLLECT_SFN_TASK_ATTEMPTS}" \
    "CollectMaxPages=${COLLECT_MAX_PAGES}" \
    "MaxAccountsPerJob=${MAX_ACCOUNTS_PER_JOB}"

patch_readonly_trust() {
  echo "==> patch readonly trust (operator + runtime-role)"
  OP_ARN="$(aws iam get-user --profile "$PROFILE" --user-name "${PREFIX}-operator" --query User.Arn --output text 2>/dev/null || true)"
  RT_ARN="arn:aws:iam::${ACCOUNT}:role/${PREFIX}-runtime-role"
  if [[ -n "${OP_ARN}" ]]; then
    POLICY="$(mktemp)"
    cat > "$POLICY" <<EOF
  {
    "Version": "2012-10-17",
    "Statement": [
      {
        "Sid": "AllowOperatorUser",
        "Effect": "Allow",
        "Principal": { "AWS": "${OP_ARN}" },
        "Action": "sts:AssumeRole"
      },
      {
        "Sid": "AllowRuntimeRole",
        "Effect": "Allow",
        "Principal": { "AWS": "${RT_ARN}" },
        "Action": "sts:AssumeRole"
      }
    ]
  }
EOF
    aws iam update-assume-role-policy --profile "$PROFILE" \
      --role-name "${PREFIX}-readonly" --policy-document "file://${POLICY}"
    rm -f "$POLICY"
  else
    echo "operator user not found; skipping trust patch (runtime-role CFN trust still applies)"
  fi
}
if [[ "$MEMBER_MODE" != "1" ]]; then patch_readonly_trust; fi

prompt "5. Build frontend and sync to CloudFront origin"
CONFIRM_ACCOUNT_ID="$ACCOUNT" YES=1 AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
  bash "$ROOT/deploy/deploy_frontend.sh"

if [[ "$MEMBER_MODE" == "1" ]]; then
  echo "==> 6. registry: add accounts with deploy/seed_registry.sh (dry-run first), table=$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='RegistryTableName'].OutputValue" --output text)"
else
  prompt "6. seed_portfolio.sh"
  CONFIRM_ACCOUNT_ID="$ACCOUNT" YES=1 AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
    bash "$ROOT/deploy/seed_portfolio.sh"
fi

if [[ "$SKIP_SMOKE" != "1" ]]; then
  prompt "7. smoke_test.sh"
  AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" STACK_PREFIX="$PREFIX" \
    bash "$ROOT/deploy/smoke_test.sh"
else
  echo "==> smoke skipped"
fi

CFURL="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='CloudFrontURL'].OutputValue" --output text)"
API="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='HttpApiEndpoint'].OutputValue" --output text)"
echo ""
echo "8. CloudFrontURL=${CFURL}"
echo "   HttpApiEndpoint=${API}"
echo "deploy.sh DONE"
