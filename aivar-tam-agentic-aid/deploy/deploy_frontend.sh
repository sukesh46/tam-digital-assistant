#!/usr/bin/env bash
# Build SPA and sync to CloudFront origin (frontend bucket).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"

FRONT="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='FrontendBucketName'].OutputValue" --output text)"
DIST="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='CloudFrontDistributionId'].OutputValue" --output text 2>/dev/null || true)"
CFURL="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='CloudFrontURL'].OutputValue" --output text)"

cd "$ROOT/frontend"
npm ci
npm run build
printf '%s\n' '{"apiBase":"/api"}' > dist/config.json

aws s3 sync dist/ "s3://${FRONT}/" --profile "$PROFILE" --region "$REGION" --delete \
  --cache-control "public,max-age=60"

if [[ -n "${DIST}" && "${DIST}" != "None" ]]; then
  aws cloudfront create-invalidation --profile "$PROFILE" --distribution-id "$DIST" --paths '/*' >/dev/null
else
  # Fallback: resolve distribution id from URL domain
  DOMAIN="${CFURL#https://}"
  DIST="$(aws cloudfront list-distributions --profile "$PROFILE" \
    --query "DistributionList.Items[?DomainName=='${DOMAIN}'].Id | [0]" --output text)"
  if [[ -n "${DIST}" && "${DIST}" != "None" ]]; then
    aws cloudfront create-invalidation --profile "$PROFILE" --distribution-id "$DIST" --paths '/*' >/dev/null
  fi
fi

echo "FrontendBucket=${FRONT}"
echo "CloudFrontURL=${CFURL}"
