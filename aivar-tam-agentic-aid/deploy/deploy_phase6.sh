#!/usr/bin/env bash
# Phase 6 deploy: base + readonly update + ARM64 image + lambda zip + app stack.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -x "$ROOT/../.venv/bin/python" ]]; then PYTHON="$ROOT/../.venv/bin/python"; else PYTHON=python3; fi
"$PYTHON" "$ROOT/scripts/secret_scan.py" --root "$ROOT"

PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
TAG="${IMAGE_TAG:-$(date +%Y%m%d%H%M%S)}"

ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --query Account --output text)"
echo "deploy_phase6 account=****${ACCOUNT: -4} region=${REGION}"
if [[ "${CONFIRM_ACCOUNT_ID:-}" != "$ACCOUNT" ]]; then
  read -r -p "Type full account ID: " TYPED
  [[ "$TYPED" == "$ACCOUNT" ]] || { echo abort; exit 4; }
fi
if [[ "${YES:-0}" != "1" ]]; then
  read -r -p "Proceed with Phase 6 deploy? (yes/no): " ANS
  [[ "$ANS" == "yes" ]] || exit 5
fi

echo "==> 00-base"
aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-base" \
  --template-file "$ROOT/infra/00-base.yaml" \
  --parameter-overrides "PrefixName=${PREFIX}" "OwnerTag=Sukesh"

echo "==> 05-readonly (trust includes runtime-role)"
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

echo "==> ecr login + docker buildx arm64 push ${IMAGE}"
aws ecr get-login-password --profile "$PROFILE" --region "$REGION" \
  | docker login --username AWS --password-stdin "${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"
docker buildx build --platform linux/arm64 -f "$ROOT/agent/Dockerfile" -t "$IMAGE" --push "$ROOT"

echo "==> package API lambda"
STAGE="$(mktemp -d)"
mkdir -p "$STAGE"
cp -R "$ROOT/backend" "$STAGE/backend"
cp -R "$ROOT/config" "$STAGE/config"
( cd "$STAGE" && zip -qr "$ROOT/out/api.zip" backend config )
aws s3 cp "$ROOT/out/api.zip" "s3://${ARTIFACTS}/lambda/api.zip" --profile "$PROFILE" --region "$REGION"

echo "==> 10-app"
aws cloudformation deploy --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" \
  --template-file "$ROOT/infra/10-app.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    "PrefixName=${PREFIX}" "OwnerTag=Sukesh" \
    "AgentImageUri=${IMAGE}" "ArtifactsBucket=${ARTIFACTS}" \
    "ApiLambdaKey=lambda/api.zip" \
    "ModelId=apac.amazon.nova-micro-v1:0" "ModelRegion=${REGION}" \
    "CodeProtocol=fenced" "DeckPreferFallback=1"

echo "==> patch readonly trust to allow runtime-role"
OP_ARN="$(aws iam get-user --profile "$PROFILE" --user-name "${PREFIX}-operator" --query User.Arn --output text)"
RT_ARN="arn:aws:iam::${ACCOUNT}:role/${PREFIX}-runtime-role"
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

FRONT="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='FrontendBucketName'].OutputValue" --output text)"
aws s3 cp "$ROOT/frontend/public/index.html" "s3://${FRONT}/index.html" --profile "$PROFILE" --region "$REGION" \
  --content-type text/html

CONFIRM_ACCOUNT_ID="$ACCOUNT" YES=1 AWS_PROFILE="$PROFILE" AWS_REGION="$REGION" \
  "$ROOT/deploy/seed_portfolio.sh"

CFURL="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='CloudFrontURL'].OutputValue" --output text)"
API="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='HttpApiEndpoint'].OutputValue" --output text)"
echo "CloudFrontURL=${CFURL}"
echo "HttpApiEndpoint=${API}"
echo "deploy_phase6 DONE"
