# Propose only — remove Bedrock model invoke once gateway is sole path

**Status:** STOP — do not apply until `MODEL_PROVIDER=gateway` is the only production path and live comparison is accepted.

## Diff (RuntimeRole inline policy)

Remove this statement from `infra/10-app.yaml` `RuntimeRole`:

```yaml
              - Sid: BedrockModel
                Effect: Allow
                Action:
                  - bedrock:InvokeModel
                  - bedrock:InvokeModelWithResponseStream
                  - bedrock:Converse
                  - bedrock:ConverseStream
                Resource: "*"
```

Keep `Sid: CodeInterpreter` (AgentCore Code Interpreter actions).

## Also propose (still STOP)

- Runtime `ssm:GetParameter` on `${EXTERNAL_ID_PARAM_PREFIX}/*` and broader `sts:AssumeRole` for customer accounts when enabling `CROSS_ACCOUNT_MODE=external_id` (UNVERIFIED org-condition scoping).
