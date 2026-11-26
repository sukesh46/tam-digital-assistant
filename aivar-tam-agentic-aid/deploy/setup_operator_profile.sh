#!/usr/bin/env bash
# Create (or rotate) access keys for aivar-tam-aid-operator into ~/.aws (OUTSIDE repo).
# Never prints secret to logs beyond aws configure. Requires typed account ID + yes.
set -euo pipefail

PROFILE_NAME="${OPERATOR_AWS_PROFILE:-aivar-tam-aid-operator}"
USER_NAME="${OPERATOR_USER_NAME:-aivar-tam-aid-operator}"
ROOT_PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"

echo "==> sts (admin profile=${ROOT_PROFILE})"
ACCOUNT="$(aws sts get-caller-identity --profile "$ROOT_PROFILE" --region "$REGION" --query Account --output text)"
echo "account=****${ACCOUNT: -4} user=${USER_NAME} -> ~/.aws profile ${PROFILE_NAME}"

if [[ "${CONFIRM_ACCOUNT_ID:-}" != "$ACCOUNT" ]]; then
  read -r -p "Type the full AWS account ID to proceed: " TYPED
  if [[ "$TYPED" != "$ACCOUNT" ]]; then
    echo "Account confirmation failed — aborting."
    exit 4
  fi
fi

if [[ "${YES:-0}" != "1" ]]; then
  read -r -p "Create access key for ${USER_NAME} and write profile ${PROFILE_NAME} under ~/.aws? (yes/no): " ANS
  if [[ "$ANS" != "yes" ]]; then
    echo "Aborted."
    exit 5
  fi
fi

# Delete existing keys if any (keep at most one)
EXISTING="$(aws iam list-access-keys --profile "$ROOT_PROFILE" --user-name "$USER_NAME" --query 'AccessKeyMetadata[].AccessKeyId' --output text)"
for KEY in $EXISTING; do
  echo "==> deleting existing access key ${KEY:0:4}****"
  aws iam delete-access-key --profile "$ROOT_PROFILE" --user-name "$USER_NAME" --access-key-id "$KEY"
done

echo "==> create-access-key"
CREDS="$(aws iam create-access-key --profile "$ROOT_PROFILE" --user-name "$USER_NAME" --output json)"
AK="$(echo "$CREDS" | jq -r .AccessKey.AccessKeyId)"
SK="$(echo "$CREDS" | jq -r .AccessKey.SecretAccessKey)"

aws configure set aws_access_key_id "$AK" --profile "$PROFILE_NAME"
aws configure set aws_secret_access_key "$SK" --profile "$PROFILE_NAME"
aws configure set region "$REGION" --profile "$PROFILE_NAME"

# Unset locals
unset CREDS AK SK

echo "==> waiting for IAM access-key propagation"
sleep 15
echo "==> verify assume chain"
aws sts get-caller-identity --profile "$PROFILE_NAME" --output json | jq '{Arn,Account}'
echo "setup_operator_profile DONE (secrets only in ~/.aws/credentials — not in repo)"
