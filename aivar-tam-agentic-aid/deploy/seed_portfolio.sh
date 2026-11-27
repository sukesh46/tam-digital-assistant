#!/usr/bin/env bash
set -euo pipefail
PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
# Must match infra/10-app.yaml PortfolioSeedTamId / Lambda DEFAULT_TAM_ID.
TAM_ID="${DEFAULT_TAM_ID:-tam-sukesh}"

ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --query Account --output text)"
TABLE="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='PortfoliosTableName'].OutputValue" --output text)"

echo "Seeding portfolio tam_id=${TAM_ID} account=****${ACCOUNT: -4} table=${TABLE}"
if [[ "${CONFIRM_ACCOUNT_ID:-}" != "$ACCOUNT" ]]; then
  read -r -p "Type account ID to seed: " TYPED
  [[ "$TYPED" == "$ACCOUNT" ]] || { echo abort; exit 4; }
fi
if [[ "${YES:-0}" != "1" ]]; then
  read -r -p "Proceed? (yes/no): " ANS
  [[ "$ANS" == "yes" ]] || exit 5
fi

aws dynamodb put-item --profile "$PROFILE" --region "$REGION" --table-name "$TABLE" \
  --item "{
    \"tam_id\":{\"S\":\"${TAM_ID}\"},
    \"customer_id\":{\"S\":\"cust-personal\"},
    \"customer_name\":{\"S\":\"Sukesh test\"},
    \"account_ids\":{\"L\":[{\"S\":\"${ACCOUNT}\"}]},
    \"member_account_ids\":{\"L\":[{\"S\":\"${ACCOUNT}\"}]}
  }"
echo "seed_portfolio DONE"
