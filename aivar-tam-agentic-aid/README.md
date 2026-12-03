# Aivar x TAM - Agentic Aid

TAMs select customer accounts from their portfolio and a review period. The
system collects read-only AWS data, normalises it, and produces a QBR `.pptx`
from a branded template. UI copy, docs, comments and deck text use
**customers** (never the plural of the boto3 service-handle word).

Owner: Sukesh (`sukesh.umesh1@gmail.com`). Default region in settings: `ap-south-1`.
Member-account LiteLLM path: **us-east-1** — see
`deploy/MEMBER_USEAST_LITELLM.md` (branch `tam-member-mode`).

**Instructions:** `docs/CURSOR_INSTRUCTIONS_V2.md` supersedes v1. Build in the
phase order in section 23; stop and report after each phase.

## Layout

- `skills/sbr-deck-builder/` — SBR skill (today's deck); `skills/qbr-deck-builder/` — QBR v1; shared helpers in `skills/_shared/` (do not rewrite helper API names)
- `config/settings.py` — only module that reads environment variables
- `backend/api/` — API Lambda
- `agent/` — AgentCore Runtime container + pipeline
- `frontend/` — React SPA
- `infra/` — CloudFormation (`00-base`, `10-app`)
- `deploy/` — preflight / deploy / teardown / smoke

## Local setup

```bash
cd aivar-tam-agentic-aid
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # never commit .env
export AWS_PROFILE=default   # profile lives in ~/.aws, not in this repo
```

## Checks

```bash
python scripts/secret_scan.py
pytest -q
```

## Deploy / smoke / teardown

```bash
export AWS_PROFILE=default AWS_REGION=ap-south-1
export CONFIRM_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"

# Full idempotent deploy (prompts unless YES=1 or --yes)
YES=1 ./deploy/deploy.sh --yes --skip-preflight   # or omit --skip-preflight

./deploy/smoke_test.sh
DRY_RUN=1 CONFIRM_PREFIX=aivar-tam-aid ./deploy/teardown.sh   # inventory only
# CONFIRM_PREFIX=aivar-tam-aid YES=1 ./deploy/teardown.sh     # destructive
```

Live UI: CloudFront URL from stack output `CloudFrontURL` (e.g. after deploy).

Root AWS credentials are for human CLI deploy/teardown only. They must never
appear in files, images, Lambda env, or commits.
