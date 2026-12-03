# Member-account deploy — us-east-1 + LiteLLM Sonnet

Branch: `tam-member-mode`. Cognito stays off. Same member account hosts the
stack and is the only Mode 2 collect target (`DEFAULT_TAM_ID` + portfolio seed).

## Prerequisites

1. Temporary AWS credentials (or profile) for the **member** account.
2. AgentCore + required service quotas available in **us-east-1**.
3. Read-only role in that account (deploy `infra/05-readonly.yaml` so the name
   is `${STACK_PREFIX}-readonly`, matching the runtime env). Trust the runtime
   role `arn:aws:iam::<account>:role/${STACK_PREFIX}-runtime-role`.
4. LiteLLM base URL, model alias (Sonnet 5.5), and API key. **Do not** put the
   key in git, images, or plain Lambda env.

## Create the LiteLLM secret

```bash
export AWS_PROFILE=member AWS_REGION=us-east-1
# Prefer JSON so the runtime can pick api_key:
aws secretsmanager create-secret \
  --name aivar-tam-aid-litellm \
  --secret-string '{"api_key":"PASTE_LITELLM_KEY_HERE"}'
# Note the ARN from the response → LITELLM_SECRET_ARN
```

## Deploy overrides

```bash
export AWS_PROFILE=member
export AWS_REGION=us-east-1
export CONFIRM_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"

export MODEL_PROVIDER=litellm
export MODEL_REGION=us-east-1
# Bedrock profile id kept for docs/health fallback; LiteLLM uses LITELLM_MODEL.
export MODEL_ID=us.anthropic.claude-sonnet-5-5
export LITELLM_BASE_URL="https://YOUR-LITELLM-HOST"   # no /chat/completions suffix
export LITELLM_MODEL="claude-sonnet-5-5"             # org alias — confirm at wire-up
export LITELLM_SECRET_ARN="arn:aws:secretsmanager:us-east-1:ACCOUNT:secret:aivar-tam-aid-litellm-XXXX"

export CODE_PROTOCOL=fenced
export DECK_PREFER_FALLBACK=0          # use Sonnet, not deterministic fallback
export EXECUTION_MODE=microvm          # one Map item for one member is fine

YES=1 ./deploy/deploy.sh --yes --skip-preflight
# then seed portfolio (same account as member_account_ids):
YES=1 CONFIRM_ACCOUNT_ID="$CONFIRM_ACCOUNT_ID" ./deploy/seed_portfolio.sh
```

`deploy.sh` passes `ModelProvider`, `LiteLLMBaseUrl`, `LiteLLMModel`, and
`LiteLLMSecretArn` into `infra/10-app.yaml`. The runtime role gets
`secretsmanager:GetSecretValue` on that ARN only when the ARN is non-empty.

## UI / DynamoDB

- No Cognito: API uses `DEFAULT_TAM_ID` / `PortfolioSeedTamId`.
- After seed, New Review lists the deploy account as the sole member (Mode 2).
- Select that same account ID when starting a review.

## Verify

```bash
curl -sS "$API/api/health"   # model_provider=litellm, model_id=<LITELLM_MODEL>
curl -sS "$API/api/portfolio"
# POST /api/jobs with that member account, poll until succeeded
```

## Out of scope here

- Cognito / multi-TAM portfolios
- Cross-account ExternalId member mode
- Tearing down the personal `ap-south-1` stack
