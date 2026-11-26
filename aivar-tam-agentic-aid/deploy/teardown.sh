#!/usr/bin/env bash
# Tear down aivar-tam-aid stacks and related buckets/images. Never touches other resources.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
DRY_RUN="${DRY_RUN:-0}"

echo "teardown profile=$PROFILE region=$REGION"
ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --query Account --output text)"
echo "account=****${ACCOUNT: -4}"

empty_bucket() {
  local b="$1"
  [[ -z "$b" || "$b" == "None" ]] && return 0
  echo "  empty s3://$b"
  if [[ "$DRY_RUN" == "1" ]]; then return 0; fi
  aws s3 rm "s3://${b}" --recursive --profile "$PROFILE" --region "$REGION" || true
}

stack_output() {
  local stack="$1" key="$2"
  aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
    --stack-name "$stack" \
    --query "Stacks[0].Outputs[?OutputKey=='${key}'].OutputValue" --output text 2>/dev/null || true
}

APP_EXISTS=0
BASE_EXISTS=0
aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-app" >/dev/null 2>&1 && APP_EXISTS=1 || true
aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-base" >/dev/null 2>&1 && BASE_EXISTS=1 || true

FRONT=""; OUTB=""; ARTIFACTS=""; ECR_NAME=""
if [[ "$APP_EXISTS" == "1" ]]; then
  FRONT="$(stack_output "${PREFIX}-app" FrontendBucketName)"
  OUTB="$(stack_output "${PREFIX}-app" OutputsBucketName)"
fi
if [[ "$BASE_EXISTS" == "1" ]]; then
  ARTIFACTS="$(stack_output "${PREFIX}-base" ArtifactsBucketName)"
  ECR_NAME="$(stack_output "${PREFIX}-base" EcrRepositoryName)"
fi

ECR_COUNT=0
if [[ -n "$ECR_NAME" && "$ECR_NAME" != "None" ]]; then
  ECR_COUNT="$(aws ecr list-images --profile "$PROFILE" --region "$REGION" --repository-name "$ECR_NAME" \
    --query 'length(imageIds)' --output text 2>/dev/null || echo 0)"
fi

echo ""
echo "Will remove:"
echo "  stacks: ${PREFIX}-app, ${PREFIX}-readonly, ${PREFIX}-base"
echo "  frontend bucket: ${FRONT:-none}"
echo "  outputs bucket:  ${OUTB:-none}"
echo "  artifacts bucket:${ARTIFACTS:-none}"
echo "  ECR repo:        ${ECR_NAME:-none} (images≈${ECR_COUNT})"
echo "  Project tag filter for leftover scan: Project=aivar-tam-aid / aivar-tam-aid"
echo ""

if [[ "${CONFIRM_PREFIX:-}" != "$PREFIX" ]]; then
  read -r -p "Type the stack prefix to confirm (${PREFIX}): " TYPED
  [[ "$TYPED" == "$PREFIX" ]] || { echo "prefix mismatch; abort"; exit 4; }
fi
if [[ "${YES:-0}" != "1" && "$DRY_RUN" != "1" ]]; then
  read -r -p "Proceed with DESTRUCTIVE teardown? (yes/no): " ANS
  [[ "$ANS" == "yes" ]] || { echo "aborted"; exit 5; }
fi

if [[ "$DRY_RUN" == "1" ]]; then
  echo "DRY_RUN=1 — no deletes performed"
  exit 0
fi

echo "==> empty buckets"
empty_bucket "$FRONT"
empty_bucket "$OUTB"
empty_bucket "$ARTIFACTS"

echo "==> delete ${PREFIX}-app"
if [[ "$APP_EXISTS" == "1" ]]; then
  aws cloudformation delete-stack --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-app"
  aws cloudformation wait stack-delete-complete --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-app"
fi

echo "==> delete ${PREFIX}-readonly"
if aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-readonly" >/dev/null 2>&1; then
  aws cloudformation delete-stack --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-readonly"
  aws cloudformation wait stack-delete-complete --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-readonly" || true
fi

echo "==> delete ECR images"
if [[ -n "$ECR_NAME" && "$ECR_NAME" != "None" ]]; then
  IMAGES="$(aws ecr list-images --profile "$PROFILE" --region "$REGION" --repository-name "$ECR_NAME" \
    --query 'imageIds' --output json)"
  if [[ "$IMAGES" != "[]" ]]; then
    aws ecr batch-delete-image --profile "$PROFILE" --region "$REGION" \
      --repository-name "$ECR_NAME" --image-ids "$IMAGES" >/dev/null || true
  fi
fi

echo "==> delete ${PREFIX}-base"
if [[ "$BASE_EXISTS" == "1" ]]; then
  aws cloudformation delete-stack --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-base"
  aws cloudformation wait stack-delete-complete --profile "$PROFILE" --region "$REGION" --stack-name "${PREFIX}-base"
fi

echo "==> verify stacks gone"
for s in "${PREFIX}-app" "${PREFIX}-base" "${PREFIX}-readonly"; do
  if aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" --stack-name "$s" >/dev/null 2>&1; then
    echo "WARN: stack still present: $s"
  else
    echo "gone: $s"
  fi
done

echo "==> leftover resources tagged Project=aivar-tam-aid (Resource Groups Tagging API)"
aws resourcegroupstaggingapi get-resources --profile "$PROFILE" --region "$REGION" \
  --tag-filters Key=Project,Values=aivar-tam-aid \
  --query 'ResourceTagMappingList[].ResourceARN' --output text || true

echo "teardown.sh DONE"
