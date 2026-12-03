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
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
TAG="${IMAGE_TAG:-$(date +%Y%m%d%H%M%S)}"
MODEL_ID="${MODEL_ID:-apac.amazon.nova-micro-v1:0}"
MODEL_REGION="${MODEL_REGION:-$REGION}"
MODEL_PROVIDER="${MODEL_PROVIDER:-bedrock}"
LITELLM_BASE_URL="${LITELLM_BASE_URL:-}"
LITELLM_MODEL="${LITELLM_MODEL:-}"
LITELLM_SECRET_ARN="${LITELLM_SECRET_ARN:-}"
CODE_PROTOCOL="${CODE_PROTOCOL:-fenced}"
DECK_PREFER_FALLBACK="${DECK_PREFER_FALLBACK:-1}"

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

prompt "1b. Deploy infra/05-readonly.yaml"
aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-readonly" \
  --template-file "$ROOT/infra/05-readonly.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides "PrefixName=${PREFIX}" "OwnerTag=Sukesh" "RoleName=${PREFIX}-readonly"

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
    "ModelId=${MODEL_ID}" "ModelRegion=${MODEL_REGION}" \
    "ModelProvider=${MODEL_PROVIDER}" \
    "LiteLLMBaseUrl=${LITELLM_BASE_URL}" \
    "LiteLLMModel=${LITELLM_MODEL}" \
    "LiteLLMSecretArn=${LITELLM_SECRET_ARN}" \
    "CodeProtocol=${CODE_PROTOCOL}" "DeckPreferFallback=${DECK_PREFER_FALLBACK}" \
    "ExecutionMode=${EXECUTION_MODE:-threads}"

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

prompt "5. Build frontend and sync to CloudFront origin"
CONFIRM_ACCOUNT_ID="$ACCOUNT" YES=1 AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
  bash "$ROOT/deploy/deploy_frontend.sh"

prompt "6. seed_portfolio.sh"
CONFIRM_ACCOUNT_ID="$ACCOUNT" YES=1 AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
  bash "$ROOT/deploy/seed_portfolio.sh"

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
