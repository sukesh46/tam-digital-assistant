# Member-account deploy (us-east-1, AI gateway)

The AI gateway is the only LLM path. Model invocation on the AWS side is blocked by SCP and
the stack grants none. No Cognito: the API uses `DEFAULT_TAM_ID`.

## Order of operations

1. **Deploy the app** (`MEMBER_MODE=1` skips the personal-account operator user and portfolio seed).
2. **Customer admin creates the review role** from `infra/20-customer-readonly.yaml` in the account
   (role `AivarTAM-ReadOnly-Review`, `AgentAccountId` = the account hosting the app). The runtime role
   exists only after step 1, and IAM rejects a trust principal that does not exist yet.
3. **Seed the registry** (dry-run first). The account appears in the UI only after this.
4. **Create the gateway secret** and turn the model on (see below). Until then
   `DECK_PREFER_FALLBACK=1` builds decks deterministically with no gateway call.

## Deploy

```bash
export AWS_PROFILE=member AWS_REGION=us-east-1 MEMBER_MODE=1
export CONFIRM_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export EXECUTION_MODE=microvm CODE_PROTOCOL=fenced
./deploy/deploy.sh --skip-smoke        # prompts before every step
```

## ExternalId switch

Off while testing (`CROSS_ACCOUNT_MODE=off`, review role created with an empty `ExternalId`).
To switch on: set the SSM SecureString `/aivar-tam-aid/external-id/<account_id>`, update the
review role stack with `ExternalId`, then redeploy the app with `CROSS_ACCOUNT_MODE=external_id`.

## Registry

```bash
./deploy/seed_registry.sh deploy/registry.member-test.json         # dry-run diff
./deploy/seed_registry.sh deploy/registry.member-test.json --yes   # write
```

## Gateway secret (set by hand in Secrets Manager)

```bash
aws secretsmanager create-secret --name aivar-tam-aid-llm-gateway --secret-string file://secret.json
# secret.json: {"api_key": "..."}  (delete the file afterwards). Copy the full ARN.
```

Turn the model on (stack update; CloudFormation refuses placeholders):

```bash
export DECK_PREFER_FALLBACK=0 LLM_GATEWAY_BASE_URL="https://<host>"   # no /chat/completions
export LLM_GATEWAY_SECRET_ARN="<arn>" LLM_MODEL_AUTHOR="<sonnet alias>" LLM_MODEL_LIGHT="<haiku alias>"
./deploy/deploy.sh --skip-smoke
```

Bounds: 60 s per request, 3 attempts, 300 s model budget per deck, and a breaker that stops calling
the gateway after two sections fail in a row. After that the deterministic fallback finishes the deck.

## Verify

```bash
curl -sS "$API/api/health"
curl -sS "$API/api/registry"
```
