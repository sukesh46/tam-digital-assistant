# Aivar x TAM - Agentic Aid: implementation instructions for Cursor

Read this whole document before writing any code. Build in the phase order in
section 16. After each phase, run the checks listed for it and stop to report.
**Do not guess.** Where this document says "VERIFY", read the cited AWS or
Strands documentation first and follow it over this text if they differ.

---------------------------------------------------------------------------
## 0. What is already provided (do not rewrite these)

```
skills/qbr-deck-builder/
  SKILL.md
  references/{deck-structure,layouts,data-contract,insufficient-data,python-pptx-rules,design-tokens}.md
  scripts/build_helpers.py      # smoke-tested against the real template
  assets/template.pptx          # the reference template (python-pptx base)
```
`build_helpers.py` was run end to end against `template.pptx` (9 slides, native
charts and tables, insufficient-data panel). Treat its public function names as
a contract: the skill text and the model depend on them.

---------------------------------------------------------------------------
## 1. Objective (the "what")

Tool name shown in the UI: **Aivar x TAM - Agentic Aid**.

Technical Account Managers (TAMs) enter up to 20 AWS member account IDs and a
review period. The system collects data from AWS, normalises it, and produces
a Quarterly Business Review (QBR) deck as a downloadable `.pptx`, built from a
branded reference template. The aim is to remove mundane QBR preparation work.

This is a **test deployment in one personal, standalone AWS account** (no AWS
Organization, most APIs not enabled). It must still run end to end and produce
a deck. The code must also be ready for the real target: a management account
plus member accounts, each with its own read-only role. That later switch must
need only configuration and uncommenting, not redesign.

Use the word **"customers"**, never the plural of the boto3 service-handle word, in all UI copy, docs, comments
and deck text.

---------------------------------------------------------------------------
## 2. Non-negotiable constraints (and why)

| # | Constraint | Why |
|---|---|---|
| C1 | Region **ap-south-1** for everything deployable. | Stated by the owner; also the only region where they have Nova Micro access. |
| C2 | Root credentials are used **only by the human on their laptop** to run CLI deploy and teardown. They never appear in any file, env file, template, container image, Lambda, log or commit. | Root creds are the highest-risk secret in the account. A leak of a repo or image must not expose them. |
| C3 | The deployed app uses **only** its own execution roles, and reads AWS data by **assuming a pre-created read-only role** via STS. | Simulates the real flow; limits blast radius to read-only. |
| C4 | Everything is created by **CloudFormation** (two stacks). One teardown script removes everything. | Personal account; must be trivially reversible. |
| C5 | Model is **`amazon.nova-micro-v1:0`**, made switchable by one env var, `MODEL_ID`. | Only model available now; Sonnet is wanted later without code edits. |
| C6 | The model **writes the python-pptx code**; the deck is built **inside the AgentCore Code Interpreter**. | Owner's explicit decision. |
| C7 | A deck is **always produced**. Missing/unavailable data becomes a clearly labelled "Insufficient data" slide, never an error and never invented numbers. | Most APIs are disabled in the test account. |
| C8 | UI is **login-free now** but has a clean seam for Cognito later; users only ever see their own portfolio of account IDs. | Real deployment needs per-TAM scoping. |
| C9 | UI is never blank during work: live progress via **simple polling**. | Owner requirement. |
| C10 | Never delete, modify or update anything in the owner's account without an explicit confirmation prompt in the scripts. Log every AWS action. | Organisation policy: auditable, reversible, human-approved. |

---------------------------------------------------------------------------
## 3. Architecture (the "how", and the reasoning for each choice)

```
Browser (React SPA)
   │  HTTPS (same origin)
   ▼
CloudFront ──/*──────────► S3 (private, OAC)  : static frontend
     └─────/api/*────────► API Gateway (HTTP API)
                               │
                          Lambda "api"  (role: api-role)
                               │  1. validate account IDs against the TAM's portfolio
                               │  2. create job row (DynamoDB)
                               │  3. InvokeAgentRuntime (returns immediately)
                               ▼
                    AgentCore Runtime (ARM64 container, role: runtime-role)
                      background thread runs the PIPELINE:
                        a) STS AssumeRole -> read-only role   (payer + members)
                        b) COLLECT   (deterministic boto3, fan-out, per-source status)
                        c) NORMALISE (deterministic, schema-validated)
                        d) BUILD     (Strands agent + Nova Micro writes python-pptx code)
                                      └─► AgentCore Code Interpreter session (template + helpers + data)
                        e) PUBLISH   (.pptx -> S3 outputs bucket)
                        f) every step writes progress to DynamoDB
   ▲
   │ polling every 2s: GET /api/jobs/{id}
DynamoDB (jobs, portfolios)        S3 outputs bucket (private) ──presigned URL──► Browser download
```

Reasoning, decision by decision:

1. **Collection and normalisation are plain Python, not the model.** Nova Micro
   has a 128K context and a 10K output cap and is a small model. Numbers must
   come from code so they cannot be hallucinated, and a deterministic pipeline
   can be retried, tested and logged. The model only does what code cannot do
   well: author the slide-building snippets and short insight text.
2. **Async background run inside the Runtime** (no worker Lambda). VERIFIED:
   AgentCore Runtime supports `app.add_async_task(name)` / `complete_async_task(id)`;
   while a task is open the runtime reports `HealthyBusy` so the session is not
   reaped; sessions can run up to 8 hours; the default idle timeout is 15
   minutes. So the API Lambda calls `InvokeAgentRuntime`, the entrypoint
   returns `{"accepted": true}` at once, and work continues in a thread.
   Docs: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-long-run.html
3. **Progress lives in DynamoDB, not in the invoke response.** The browser polls
   the API Lambda, which reads DynamoDB. This is simple, survives page reloads,
   and does not need WebSockets.
4. **Deck is built in the Code Interpreter**, not in the Runtime container, per
   C6. The Runtime uploads three things into the sandbox: `template.pptx`,
   `build_helpers.py`, `slide_data.json`; the model's code runs there; the
   Runtime reads `qbr.pptx` back and uploads it to S3.
5. **Fixed helper library instead of free-form python-pptx.** Nova Micro can
   write code, but long free-form python-pptx scripts will often be cut off or
   wrong. The model writes short snippets that call one-call recipes
   (`slide_chart_with_insights(...)`). This is still "the model writes the
   code" (C6) but within a rail.
6. **Safety net:** if the model fails twice on a slide, the harness runs a
   deterministic fallback recipe for that slide so the deck still completes (C7).
7. **Same-account test, member-account-ready code:** the collection layer always
   goes through one function, `get_session_for(account_id)`, which in test mode
   assumes the read-only role in the same account and, when uncommented, assumes
   per-member roles with ExternalId (section 6).

---------------------------------------------------------------------------
## 4. Repository layout

```
aivar-tam-agentic-aid/
  README.md
  .gitignore                 # MUST include: .env, .env.*, *.pem, *.key, aws-exports*, dist/, node_modules/, .venv/, __pycache__/, out/, *.pptx (except assets/template.pptx)
  .env.example               # placeholders only, see section 5
  config/settings.py         # reads env; single source of truth
  infra/
    00-base.yaml             # ECR repo + artifacts bucket
    10-app.yaml              # everything else
  deploy/
    deploy.sh  teardown.sh  preflight.sh  seed_portfolio.sh  smoke_test.sh
  backend/
    api/                     # Lambda "api"
      handler.py  portfolio.py  jobs.py  models.py  requirements.txt
  agent/                     # AgentCore Runtime container
    Dockerfile  requirements.txt  app.py
    pipeline/
      orchestrator.py  progress.py  session_factory.py
      collectors/  base.py cost_explorer.py commitments.py cost_opt_hub.py
                   trusted_advisor.py support_cases.py inventory.py iam_security.py
      normalise/   schema.py build_slide_data.py fixtures/
      build/       deck_agent.py interpreter.py fallback.py prompts.py
      publish.py
    skills/                  # copy of /skills (baked into image)
    tests/
  frontend/                  # Vite + React + TypeScript + Tailwind
  skills/                    # source of truth (provided)
```

Stack choice and why: **Python 3.12** for backend and agent (boto3, Strands,
python-pptx and the AgentCore SDK are Python); **React + Vite + TypeScript +
Tailwind** for the SPA (fast to build, static output fits S3+CloudFront, the
UI is a handful of components, Tailwind makes the visual system in section 11
easy to apply exactly).

---------------------------------------------------------------------------
## 5. Configuration and secrets

`config/settings.py` reads environment variables with defaults; nothing else in
the codebase reads `os.environ` directly.

`.env.example` (placeholders ONLY; the real `.env` is git-ignored):
```
AWS_REGION=ap-south-1
MODEL_ID=amazon.nova-micro-v1:0        # later: a Sonnet model/profile ID
MODEL_REGION=ap-south-1
SKILL_MODE=inline                      # inline | plugin  (see section 9.6)
CODE_PROTOCOL=tool                     # tool | fenced    (see section 9.7)
STACK_PREFIX=aivar-tam-aid
READONLY_ROLE_NAME=aivar-tam-aid-readonly
# EXTERNAL_ID_PARAM=/aivar-tam-aid/external-id   # later, for member accounts
```
Rules:
- No AWS access keys anywhere. Locally the human uses an AWS CLI profile
  (e.g. `export AWS_PROFILE=aivar-root-temp`) that lives in `~/.aws`, outside
  the repo. Add a pre-commit hook or CI step running `gitleaks` (or
  `git-secrets`) and fail on any match.
- Scripts must refuse to run if `AWS_ACCESS_KEY_ID` appears in a tracked file.
- Model ID and region are read only from `settings.MODEL_ID/MODEL_REGION`.

VERIFY (preflight, section 12): Nova Micro in ap-south-1 may require an
inference profile ID (such as an `apac.`-prefixed ID) instead of the bare model
ID. The Bedrock model card lists ap-south-1, but I could not tell from the
search result whether it is in-region or via a geo profile. `preflight.sh`
must call Converse with `MODEL_ID` and print the exact error if it fails.

---------------------------------------------------------------------------
## 6. IAM design

Three roles plus the human. Use **fixed role names** so that trust policies can
reference ARNs without CloudFormation circular dependencies.

### 6.1 Read-only review role: `${STACK_PREFIX}-readonly`
Purpose: the ONLY identity used to read customer data.
- **Trust policy (same-account test):** principal `arn:aws:iam::<ACCOUNT_ID>:root`
  with a condition `ArnEquals: aws:PrincipalArn = arn:aws:iam::<ACCOUNT_ID>:role/${STACK_PREFIX}-runtime-role`.
  (Account-root principal plus a PrincipalArn condition avoids the circular reference.)
- **Commented-out block** for member accounts, to be un-commented later:
```yaml
# --- MEMBER ACCOUNT MODE (uncomment in the stack deployed to each member account) ---
# Principal: AWS: arn:aws:iam::<AGENT_ACCOUNT_ID>:role/aivar-tam-aid-runtime-role
# Condition:
#   StringEquals:
#     sts:ExternalId: <UNIQUE_PER_CUSTOMER_EXTERNAL_ID>
```
- **Permissions: least privilege, NOT the broad ReadOnlyAccess managed policy.**
  Inline policy allowing exactly (Resource `*` where the API has no resource scoping):
  `ce:Get*, ce:List*, ce:Describe*`;
  `savingsplans:Describe*`; `cost-optimization-hub:List*, cost-optimization-hub:Get*`;
  `trustedadvisor:List*, trustedadvisor:Get*`;
  `support:DescribeTrustedAdvisor*, support:DescribeCases, support:DescribeSeverityLevels`;
  `ec2:DescribeInstances, ec2:DescribeRegions`;
  `rds:DescribeDBInstances, rds:DescribeDBClusters`;
  `eks:ListClusters, eks:DescribeCluster`;
  `elasticache:DescribeCacheClusters, elasticache:DescribeReplicationGroups`;
  `iam:GetAccountSummary, iam:GetAccountPasswordPolicy, iam:GenerateCredentialReport, iam:GetCredentialReport, iam:ListAccountAliases`;
  `organizations:ListAccounts, organizations:DescribeOrganization` (management account only; harmless elsewhere);
  `sts:GetCallerIdentity`.
  VERIFY each action name against the Service Authorization Reference before
  finalising; add any missing read action that a collector needs, nothing more.
- `MaxSessionDuration: 3600`.

### 6.2 Runtime execution role: `${STACK_PREFIX}-runtime-role`
Trust: `bedrock-agentcore.amazonaws.com` (VERIFY the exact trust and the
baseline permissions in the AgentCore Runtime IAM permissions documentation).
Permissions: ECR image pull; CloudWatch Logs; X-Ray (per AgentCore docs);
`bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream` (and `Converse`)
on the configured model/profile ARNs; AgentCore Code Interpreter actions
(`bedrock-agentcore:StartCodeInterpreterSession`, `InvokeCodeInterpreter`,
`StopCodeInterpreterSession`, `GetCodeInterpreterSession` on the system
interpreter; VERIFY names); `sts:AssumeRole` on the read-only role ARN only;
`dynamodb:GetItem/UpdateItem/PutItem` on the jobs table; `s3:PutObject` on the
outputs bucket prefix `jobs/*`.

### 6.3 API Lambda role: `${STACK_PREFIX}-api-role`
Basic Lambda logging; DynamoDB read/write on jobs table, read on portfolios
table; `bedrock-agentcore:InvokeAgentRuntime` on the runtime ARN;
`s3:GetObject` on outputs bucket (to presign).

### 6.4 Human (root) - CLI only
Root is used by the owner to run `deploy.sh` and `teardown.sh`. The scripts
print the caller ARN (`sts get-caller-identity`) and require typing the
account ID to continue. Recommend (in README, as advice, not enforced) that
after testing the owner delete any root access keys they created.

### 6.5 Credential acquisition code (the seam for member accounts)
`pipeline/session_factory.py`:

```python
import boto3, time
from config import settings

_cache: dict[str, tuple[boto3.Session, float]] = {}

def _assume(role_arn: str, session_name: str, external_id: str | None = None) -> boto3.Session:
    sts = boto3.client("sts", region_name=settings.AWS_REGION)
    kwargs = dict(RoleArn=role_arn, RoleSessionName=session_name[:64], DurationSeconds=3600)
    if external_id:
        kwargs["ExternalId"] = external_id
    c = sts.assume_role(**kwargs)["Credentials"]
    return boto3.Session(
        aws_access_key_id=c["AccessKeyId"],
        aws_secret_access_key=c["SecretAccessKey"],
        aws_session_token=c["SessionToken"],
        region_name=settings.AWS_REGION,
    )

def get_session_for(account_id: str, tam_id: str) -> boto3.Session:
    """ONE place that decides how we get credentials for an account."""
    hit = _cache.get(account_id)
    if hit and hit[1] - time.time() > 300:
        return hit[0]
    session_name = f"tam-{tam_id}"                 # shows in CloudTrail: who triggered it
    # ---- TEST MODE (same account): assume the read-only role, NO ExternalId ----
    role_arn = f"arn:aws:iam::{account_id}:role/{settings.READONLY_ROLE_NAME}"
    sess = _assume(role_arn, session_name)
    # ---- MEMBER MODE: un-comment, and remove the 3 lines above ----
    # external_id = lookup_external_id(customer_id)   # from SSM Parameter Store / Secrets Manager, never from user input
    # role_arn = f"arn:aws:iam::{account_id}:role/{settings.READONLY_ROLE_NAME}"
    # sess = _assume(role_arn, session_name, external_id)
    _cache[account_id] = (sess, time.time() + 3600)
    return sess
```
Notes for Cursor:
- The ExternalId must come from a server-side store keyed by customer, never
  from the browser or the model. (Reason: confused-deputy protection.)
- `RoleSessionName` carries the TAM identity for CloudTrail auditing.
- One boto3 `Session` per account; never mutate shared credentials.
- Log (without secrets) each AssumeRole: account ID, role name, TAM ID, time.

---------------------------------------------------------------------------
## 7. CloudFormation

Two templates so that teardown is clean (an ECR repository with images and S3
buckets with objects cannot be deleted by CloudFormation unless emptied).

### 7.1 `infra/00-base.yaml` (stack `${STACK_PREFIX}-base`)
- `AWS::ECR::Repository` (scan on push; lifecycle: keep last 5 images).
- `AWS::S3::Bucket` "artifacts" for Lambda zips (private, SSE, block public access).
- Outputs: repo URI, artifacts bucket name.

### 7.2 `infra/10-app.yaml` (stack `${STACK_PREFIX}-app`)
Parameters: `AgentImageUri`, `ArtifactsBucket`, `ApiLambdaKey`, `ModelId`,
`ModelRegion`, `PortfolioSeedTamId`, `PrefixName`.
Resources:
1. `AWS::S3::Bucket` **outputs** bucket: private, SSE-S3, block public access,
   lifecycle expire objects after 7 days, `DeletionPolicy: Delete`.
2. `AWS::S3::Bucket` **frontend** bucket: private; CloudFront **Origin Access
   Control**; bucket policy allowing only that distribution.
3. `AWS::DynamoDB::Table` **jobs**: PK `job_id` (S), on-demand billing, TTL
   attribute `expires_at`.
4. `AWS::DynamoDB::Table` **portfolios**: PK `tam_id` (S) -> `account_ids` (list).
   This table is the seam where Cognito identity maps to a portfolio later.
5. IAM roles from section 6 (names fixed, as in 6).
6. `AWS::Lambda::Function` **api** (python3.12, arm64, 256 MB, 30 s timeout).
7. `AWS::ApiGatewayV2::Api` (HTTP API) with routes `POST /api/jobs`,
   `GET /api/jobs/{job_id}`, `GET /api/jobs/{job_id}/download`,
   `GET /api/portfolio`, `GET /api/health`, integrated with the Lambda.
8. `AWS::BedrockAgentCore::Runtime` (VERIFIED resource type exists in
   ap-south-1; `AgentRuntimeArtifact` accepts `ContainerConfiguration` or
   `CodeConfiguration`; we use the container). Set: `AgentRuntimeName`
   (pattern `[a-zA-Z][a-zA-Z0-9_]{0,47}` so use underscores), `RoleArn`,
   network mode PUBLIC (outbound to AWS APIs), `LifecycleConfiguration`
   with `idleRuntimeSessionTimeout` 1800 and `maxLifetime` 28800, env vars
   (`MODEL_ID`, `MODEL_REGION`, `JOBS_TABLE`, `OUTPUT_BUCKET`,
   `READONLY_ROLE_NAME`, `SKILL_MODE`, `CODE_PROTOCOL`).
   VERIFY exact property names from
   https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-runtime.html
9. `AWS::CloudFront::Distribution`: default behaviour -> frontend bucket (OAC,
   SPA fallback 403/404 -> `/index.html`); `/api/*` behaviour -> API Gateway
   origin with caching disabled and an origin request policy that forwards
   everything except the Host header. Same origin means no CORS configuration.
10. `AWS::Logs::LogGroup` for the Lambda with 14 days retention.
11. A custom resource or the deploy script seeds the `portfolios` row (the
    owner's account ID) - prefer the **script** (`seed_portfolio.sh`), simpler.

Outputs: CloudFront URL, runtime ARN, outputs bucket, jobs table name.

Code Interpreter: use the AWS-managed **system** interpreter (no stack
resource needed). VERIFY the system identifier and region in the Code
Interpreter documentation. If the system interpreter is not usable in
ap-south-1, add `AWS::BedrockAgentCore::CodeInterpreterCustom` (VERIFIED to
exist; `NetworkConfiguration.NetworkMode` allows `PUBLIC | SANDBOX | VPC`;
use `SANDBOX`, which needs no internet) and pass its ID in env.

Every resource gets tags: `Project=aivar-tam-aid`, `Owner=<owner>`, `Environment=test`,
`Managed-By=cloudformation` so cleanup can be audited.

---------------------------------------------------------------------------
## 8. Backend API (Lambda "api")

Auth seam: `portfolio.py` exposes `get_caller() -> Caller(tam_id, account_ids)`.
- Now: returns `Caller(tam_id=settings.DEFAULT_TAM_ID, account_ids=<from portfolios table>)`.
- Later: read `event.requestContext.authorizer.jwt.claims` (Cognito) -> `tam_id`
  -> same table. Nothing else in the code changes. Leave a clearly marked,
  commented Cognito authorizer block in `10-app.yaml`.

Endpoints:
- `GET /api/portfolio` -> `{tam_id, account_ids: [...]}`. The UI shows ONLY these.
- `POST /api/jobs` body `{account_ids: [str], period: {start, end}, customer_name}`:
  - Validate: 1..20 IDs; each matches `^\d{12}$`; no duplicates; **every ID must
    be in the caller's portfolio** (else 403 listing the offending IDs); period
    is a past, month-aligned range of at most 12 months; `customer_name` 1..80
    chars, stripped of control characters.
  - Create DynamoDB item (schema below), call `InvokeAgentRuntime` with payload
    `{job_id, tam_id, account_ids, period, customer_name}`, return `202 {job_id}`.
  - `runtimeSessionId` = a UUID-based string at least 33 characters (VERIFY
    the minimum length requirement in the InvokeAgentRuntime reference).
  - Wrap in try/except: on invoke failure, mark job `failed` with a safe message.
- `GET /api/jobs/{job_id}` -> job item (progress, steps, events, manifest, result).
  Only if the job's `tam_id` equals the caller's; else 404.
  If status is `running` and `heartbeat_at` is older than 180 s, return
  `status: "stalled"` (do not modify the row).
- `GET /api/jobs/{job_id}/download` -> `{url}` presigned S3 GET, 15 minute
  expiry, `ResponseContentDisposition` attachment with a safe filename. Only when `succeeded`.

Job item schema (`jobs` table):
```
job_id, tam_id, customer_name, account_ids[], period{start,end},
status: queued|running|succeeded|failed,
stage: assume_roles|collect|normalise|build|publish|done,
percent: 0..100, heartbeat_at, created_at, expires_at (TTL, +7 days),
steps: [{key, label, state: pending|running|done|warn|failed, detail}],
sources: { "<source_key>": { status: ok|insufficient|denied|error, reason, per_account:{...} } },
events: [ {t, level, msg} ]   # keep last 100, human readable, NO secrets/ARNs
result: { s3_key, slide_count, insufficient_sections: [...], build_mode: model|fallback|mixed }
error: "safe message"
```

Logging: structured JSON logs; never log credentials, tokens or full ARNs of
assumed-role sessions. Account IDs may be logged (they are the portfolio).

---------------------------------------------------------------------------
## 9. Agent runtime (container)

### 9.1 Container
`agent/Dockerfile`: base `public.ecr.aws/docker/library/python:3.12-slim`; the
image **must be ARM64** (VERIFIED requirement from AgentCore Runtime). Install
`strands-agents`, `bedrock-agentcore`, `boto3`, `pydantic`. Copy `agent/`,
`skills/`, and `config/`. Expose 8080. Entry: `python app.py`.
Build with: `docker buildx build --platform linux/arm64 -t <ECR_URI>:<tag> --push .`
(Docker Desktop is available.)

### 9.2 `app.py` (entrypoint and async behaviour)
Use `from bedrock_agentcore import BedrockAgentCoreApp`. Pattern (VERIFIED in
the async docs): in the `@app.entrypoint` handler, call
`task_id = app.add_async_task("qbr_pipeline")`, start a `threading.Thread` that
runs `orchestrator.run(payload)` and calls `app.complete_async_task(task_id)`
in a `finally`, then return `{"accepted": True, "job_id": ...}` immediately.
Guard with a per-job lock so a duplicate invoke does not run twice.
Every unhandled exception inside the thread must set the job to `failed` with a
safe message (and still call `complete_async_task`).

### 9.3 Pipeline stages and progress
`progress.py` offers `step(key).start()/done(detail)/warn(detail)/fail(detail)`
and `event(level, msg)`; each call does one DynamoDB `UpdateItem` and refreshes
`heartbeat_at`. Percent weights: assume_roles 5, collect 40, normalise 10,
build 35, publish 10. A background ticker updates `heartbeat_at` every 20 s
while the model is thinking so the job is never "stalled" falsely.

Steps (labels shown in the UI, keep exactly):
1. "Verifying access to your accounts"
2. "Collecting cost and commitments"
3. "Collecting optimization and Trusted Advisor"
4. "Collecting support cases"
5. "Collecting inventory and security posture"
6. "Normalising data"
7. "Writing the deck"
8. "Publishing your file"

### 9.4 Collectors (deterministic)
`collectors/base.py`:
```python
@dataclass
class Result:
    status: Literal["ok","insufficient","denied","error"]
    data: dict | None = None
    reason: str = ""
    how_to_enable: str = ""
    per_account: dict[str, str] = field(default_factory=dict)

def guarded(source_key, how_to_enable, fn):
    """Run fn(); map known AWS errors to a status. NEVER raise."""
```
Error mapping (match on `ClientError.response["Error"]["Code"]`, then on
message substrings; VERIFY real error shapes during the first run in the
personal account and adjust, keeping a unit test for each mapping):
- `AccessDeniedException` / `AccessDenied` / `UnauthorizedOperation`: if message
  contains "not enabled" / "not enrolled" / "opt in" -> `insufficient`; else `denied`.
- `SubscriptionRequiredException` (Support/Trusted Advisor) -> `insufficient`
  with the support-plan reason text from `references/insufficient-data.md`.
- `DataUnavailableException` (Cost Explorer coverage/utilization) -> `insufficient`.
- `OptInRequired`, `AuthFailure` for a region -> skip that region, record in `per_account`.
- `ThrottlingException`/`TooManyRequests`: retry with botocore `adaptive` mode
  (`Config(retries={"mode":"adaptive","max_attempts":8})`), then `error`.
- anything else -> `error` with a one-line safe reason.
All reasons shown to users must be the fixed strings from
`skills/.../references/insufficient-data.md` (do not leak raw AWS messages
into the deck; raw detail goes to logs only).

Collectors and the AWS calls to use (VERIFY region endpoints for each, since
some services are served from us-east-1 only; make the client region a
per-collector constant in `settings`):
| Key | Scope | Calls | Notes |
|---|---|---|---|
| `cost` | payer | Cost Explorer `get_cost_and_usage` MONTHLY, `AmortizedCost`, group by `SERVICE` and by `LINKED_ACCOUNT`, filtered to portfolio accounts; last N months | Paginate (`NextPageToken`). Cost Explorer bills per paginated request; cache within the run. |
| `commitments` | payer | `get_savings_plans_coverage`, `get_savings_plans_utilization`, `get_reservation_coverage`, `get_reservation_utilization`; `savingsplans.describe_savings_plans` | Standalone account without commitments -> `insufficient` (no data), not an error. |
| `optimization` | payer | Cost Optimization Hub `list_recommendations` (paginated; use `includeAllRecommendations=False` for the deduplicated view) | Not enrolled -> `insufficient`. |
| `trusted_advisor` | per account | Prefer the Trusted Advisor API (`trustedadvisor` client: list checks/recommendations); fallback Support API `describe_trusted_advisor_checks` + results | Needs a paid support plan -> `insufficient`. |
| `support` | per account | Support API `describe_cases(includeResolvedCases=True, afterTime=...)` paginated | Basic plan -> `SubscriptionRequiredException` -> `insufficient`. |
| `inventory` | per account x active region | `ec2.describe_regions`, then `describe_instances`, `rds.describe_db_instances`/clusters, `eks.list_clusters`/`describe_cluster`, `elasticache.describe_*` | Fan out regions with a bounded pool; empty results are `ok` with zero rows. |
| `security` | per account | `iam.get_account_summary` (root MFA, root keys), credential report (generate then poll with backoff), `get_account_password_policy` (`NoSuchEntity` = a finding, not an error) | |

Fan-out rules: bounded `ThreadPoolExecutor` (max 6 workers overall, max 4
regions at once per account); each task has its own try/except via `guarded`;
overall collect-stage timeout 10 minutes; partial results are kept.
Record `per_account` status for every fan-out source. At most 20 accounts
(re-validate server-side here too).

### 9.5 Normalisation
`normalise/schema.py` defines pydantic models matching
`skills/.../references/data-contract.md` exactly. `build_slide_data.py`:
raw -> canonical -> slide-ready. Rules:
- All aggregation, totals, percentages and top-N are computed in code.
- Money cells are pre-formatted (`$12.3K`, `$1.2M`), percentages have one decimal.
- Top 5 services plus an "Other" bucket; top 12 rows for any table.
- Every section is wrapped in the status envelope. A section is `ok` if at
  least one account/source returned data; `insufficient` if every account says
  not-enabled/no-data; `denied`/`error` accordingly.
- Validate the whole object with pydantic before saving; on validation failure
  convert that section to `error` rather than failing the job.
- Add a `coverage` table: every source, its scope, status, short note.
- Save `slide_data.json` to S3 under `jobs/<job_id>/slide_data.json` (the
  manifest and the audit trail) and keep the raw JSON under `jobs/<job_id>/raw/`.
- Unit tests with fixtures covering: all-ok, all-insufficient (the expected
  state of the personal account), mixed, and malformed API responses.

### 9.6 The Strands agent and the skill
`build/deck_agent.py` uses Strands:
```python
from strands import Agent
from strands.models import BedrockModel
model = BedrockModel(model_id=settings.MODEL_ID, region_name=settings.MODEL_REGION,
                     temperature=0.2, max_tokens=4096)
```
Keep `max_tokens` well under the 10K output cap and ask for small snippets.

Skill loading, two modes behind `SKILL_MODE`:
- `inline` (default for Nova Micro): read `SKILL.md` body plus
  `references/deck-structure.md`, `python-pptx-rules.md`,
  `insufficient-data.md`, and a trimmed `data-contract.md`, and place them in
  the system prompt. Reason: progressive loading needs the model to call a
  skill-loading tool correctly, which a small model may not do reliably, and
  the combined text is only a few thousand tokens of a 128K window.
- `plugin`: use the Strands plugin (VERIFIED API):
  ```python
  from strands import Agent
  from strands.vended_plugins.skills import AgentSkills
  plugin = AgentSkills(skills=["./skills/qbr-deck-builder"])
  agent = Agent(model=model, plugins=[plugin], tools=[run_python])
  ```
  Use this when `MODEL_ID` is switched to Sonnet. Docs:
  https://strandsagents.com/docs/user-guide/sdk/plugins/skills/index.md
  Note: the skill folder name must equal the `name:` in SKILL.md
  (`qbr-deck-builder`); the plugin lists a limited number of resource files, and
  we ship 6 references, within limits.

### 9.7 Code authoring loop (how the model's code runs)
Single tool: `run_python(code: str) -> str` that sends code to the Code
Interpreter session and returns stdout/stderr (truncated to 2,000 chars).
Harness behaviour in `deck_agent.py`:
1. Start ONE Code Interpreter session for the job (`interpreter.py`).
2. Upload `template.pptx`, `build_helpers.py`, `data/slide_data.json`.
3. For each slide group in `deck-structure.md` (cover+agenda; each section
   with its slides; closing), send the model a short task: the section name,
   that section's JSON subset (not the whole file), and the recipe list. The
   model replies by calling `run_python` with a short snippet.
   Chunking by section keeps prompts small and failures local.
4. After each call, verify by asking the interpreter for
   `len(prs.slides)` (expose helper `slide_count()` if needed) and compare with
   the expected count for that section.
5. If the snippet errors: feed the error back, allow up to 2 retries.
   Still failing -> `fallback.py` runs the deterministic recipe for that
   section directly through the interpreter (`slide_insufficient` or a plain
   `slide_table`/chart from the data) and logs `build_mode=mixed`.
6. Final: run `prune_empty_placeholders()`, `check_deck()`; if issues, one
   repair attempt, then accept with a warning event. `save_deck("qbr.pptx")`.
7. Read `qbr.pptx` back to the Runtime.

`CODE_PROTOCOL=fenced` (fallback if Nova Micro's tool calling proves flaky,
VERIFY by testing first): do not use Strands tool calling; instead tell the
model to reply with exactly one fenced ```python block and have the harness
extract and execute it. Implement only if `tool` mode fails the acceptance test
in section 14.

Code Interpreter API usage (VERIFIED existence of `invoke_code_interpreter`
and the `executeCode` pattern in the AWS blog; VERIFY the `writeFiles` /
`readFiles` argument shapes and the binary handling in the current docs):
```python
from bedrock_agentcore.tools.code_interpreter_client import CodeInterpreter
ci = CodeInterpreter(settings.AWS_REGION)
ci.start()                                   # VERIFY: identifier argument for the system interpreter
ci.invoke("writeFiles", {...})               # template, helpers, data
r = ci.invoke("executeCode", {"code": code, "language": "python", "clearContext": False})
# ... read results from r["stream"] events
ci.stop()                                    # always in a finally block
```
Binary handling (the template is about 5 MB): first try the documented binary
path in `writeFiles`/`readFiles`. If binary is not supported, upload/download
as **base64 text in chunks** and decode/encode inside the sandbox with
`executeCode`. Implement this as a small, tested pair of functions
`put_binary(path, bytes)` and `get_binary(path) -> bytes`. `preflight.sh`
must prove a round trip of the real template.
Confirm `import pptx` works inside the sandbox in the preflight (it is
documented as pre-installed; do not assume).
Sessions: default 15 minutes (extendable); set the session timeout to at least
30 minutes (VERIFY parameter) and re-create + re-upload on expiry.

### 9.8 Prompts (`build/prompts.py`)
System prompt skeleton (the skill text is appended):
```
You write short Python snippets that build a PowerPoint using ONLY the helper
functions described below. You call the tool run_python with the snippet.
You never invent numbers. You only use values from the JSON you are given.
If a section's status is not "ok", call slide_insufficient with the given
reason. Keep each snippet under 40 lines. Reply with tool calls only.
```
Per-section user message template:
```
SECTION: {name}
SLIDES TO BUILD (in order): {list from deck-structure}
DATA (JSON): {section_json}
CUSTOMER: {customer_name}   PERIOD: {period_label}
Build these slides now.
```
Never include account IDs of other customers, credentials, ARNs or role names
in any prompt.

### 9.9 Publish
`publish.py`: upload `qbr.pptx` to `s3://<outputs>/jobs/<job_id>/<safe_name>.pptx`
with SSE; set job `succeeded`, `result.slide_count`, `insufficient_sections`,
`build_mode`. Safe filename: `QBR_<customer slug>_<period>.pptx`.

---------------------------------------------------------------------------
## 10. Insufficient data behaviour (end to end)

Expected state in the owner's personal account: Cost Explorer may be disabled,
Savings Plans/RI empty, Cost Optimization Hub not enrolled, Trusted Advisor and
Support limited by plan, Organizations absent. Required behaviour:
- Every collector returns a `Result`; none raises.
- Normaliser marks sections `insufficient` with fixed reason and how-to-enable text.
- The agent builds the deck with "Insufficient data" slides; the **coverage
  slide** states for each source: scope, status and the reason.
- The UI results page shows a **Data coverage heatmap** (section 11.6) and the
  run is marked "Completed with limited data" (amber), not failed.
- The deck is still produced. A run is `failed` ONLY if the template cannot be
  opened, the interpreter session cannot be created, or S3 upload fails.

---------------------------------------------------------------------------
## 11. Frontend (aesthetics must match the supplied mock)

### 11.1 Mood
Light, airy, premium dashboard: one large white rounded card on a soft grey
page, generous whitespace, thin hairline borders, very soft shadows, a single
blue hue family for data, tiny uppercase labels, big bold numbers, pale tinted
status chips. No dark mode. No heavy colour. Uniform across all three pages.

### 11.2 Design tokens (Tailwind theme extension)
Colours marked (measured) were sampled from the supplied image; the rest are
visual estimates, so adjust by eye against the mock.
```
page-bg      #EBEBEB -> gradient to #F4F4F5 (measured corner #EBEBEB)
card         #FFFFFF   (measured)
tile-bg      #F6F8FA   (measured)
hairline     #E4E4E4   (measured task-card border)
ink          #111827   (headings, big numbers)
muted        #6B7280   (labels, axis text)
blue-ramp    #ECF0FB  #BCC9EE  #7591DF  #2850C7   (measured heatmap steps 1-4)
seg-dark     #4B70D7   seg-light #BCCAEB          (measured progress blocks)
chip-green   bg #E6F6EC  text #1E8A3E   (estimate)
chip-red     bg #FDE8E8  text #C0392B   (estimate)
chip-amber   text #D98E04 (dot + text)   (estimate)
chip-blue    bg #E8EEFB  text #1E3A8A   (estimate)
radius       outer card 28px; tiles/cards 14px; chips 8px; heat cells 8px
shadow       0 20px 60px rgba(0,0,0,0.08)   (very soft)
font         Inter (400/500/600/700); tabular numbers for KPIs
type scale   page title 20/600; section title 22/600; KPI label 11/600 uppercase +0.06em tracking; KPI value 36/700; body 14/400
```

### 11.3 App shell (every page)
Top bar inside the card: hamburger icon; product name **"Aivar x TAM - Agentic Aid"**
(semibold); centre tabs **New Review | Live Run | Results** (active tab = soft
grey pill, others muted); right side: search icon, bell icon, profile chip
(avatar initials "TAM", label "TAM" and role "Test mode"), settings icon. The
search/bell/settings are visual only for now (no behaviour) but must render.
A thin hairline separates the bar from content. Page background is the soft
grey gradient; the card is centred with max width 1280px and generous padding.

### 11.4 Page 1: New Review
- Title "New quarterly review". Subtitle (muted): "Choose the customers' accounts to include."
- **Portfolio table-card** (like the "Productive Apps" list): search box + Filter
  button (visual), then rows with checkbox, account ID, alias if known, and a
  muted "In your portfolio" chip. Max 20 selectable; show "n of 20 selected".
  Only accounts from `GET /api/portfolio` are shown. A secondary input
  "Add an account ID" validates `^\d{12}$` and rejects IDs outside the
  portfolio with a friendly message (server validates again).
- Fields: Customer name; Period (start month, end month; defaults to last
  quarter); read-only "Model" chip showing the configured model name from
  `/api/health` so testers can see Nova vs Sonnet.
- Primary button "Generate QBR" (royal blue #2850C7, 14px radius). Disabled
  until valid. On success navigate to Live Run with the job ID in the URL.
- A "What will be collected" card listing the seven sources as chips (muted).

### 11.5 Page 2: Live Run (never blank)
- Header KPI tiles (reuse the tile style from the mock): **Elapsed** (mm:ss),
  **Stage**, **Sources done** (n/7), **Accounts** (n). Value 36px bold.
  Delta-style chips show per-step state words, not percentages.
- **Progress bar** (blue-ramp segments like the legend bar): 8 segments for the
  8 steps; completed = #2850C7, running = #7591DF with a subtle pulse,
  pending = #ECF0FB, warn = amber, failed = red.
- **Stepper list** (left, like "My Tasks" cards): each step is a bordered card
  with title, detail line and the 5-block mini progress at right; states
  pending/running/done/warn/failed.
- **Live activity feed** (right, like the "Productive Apps" list): newest first,
  each row a small icon, message, time; auto-scroll off. Rows come from
  `events`. Use skeleton shimmer placeholders until the first events arrive.
- Poll `GET /api/jobs/{id}` **every 2 seconds** while `queued|running`; back
  off to 5 s after 2 minutes; stop on terminal state. Use `AbortController`;
  pause when the tab is hidden; show "Reconnecting..." chip on network errors
  and keep the last data on screen. If `status` is `stalled`, show an amber
  banner "This run has not reported progress for 3 minutes" with a Refresh button.
- Optimistic UI: show the stepper and shimmer immediately after submit, before
  the first poll returns.
- On `succeeded` auto-navigate to Results after 1.5 s with a success toast.

### 11.6 Page 3: Results
- Header tiles: **Slides**, **Sources collected** (n/7), **Insufficient
  sections**, **Build mode** (model / mixed / fallback).
- **Download button** (primary): calls `/download`, then triggers the browser
  download from the presigned URL. States: idle, preparing, ready, expired
  (re-request). Show file name and size.
- **Data coverage heatmap**: rows = sources, columns = accounts; cell colour
  from the blue ramp (ok = #2850C7, partial = #7591DF, insufficient = #ECF0FB
  with a thin amber outline, denied/error = amber/red outline) with a legend bar
  like the mock's 50-800 scale but labelled Not available / Partial / Collected.
- **Section list** (like "Productive Apps"): each deck section with a status
  chip (Collected = green, Limited data = amber, Not collected = grey, Error = red)
  and the one-line reason for non-ok.
- Banner when limited: "This deck was generated with limited data. Sources
  that were unavailable are marked 'Insufficient data' in the deck."
- Past runs list (from `localStorage` job IDs plus API fetch) for this TAM.
- Note: no in-browser slide preview in v1 (needs PPTX rendering, which the
  Code Interpreter does not provide). Keep a placeholder card "Preview coming later".

### 11.7 Frontend engineering rules
React Router with 3 routes; TanStack Query for polling (`refetchInterval`);
Zustand or context for the draft form; strict TypeScript; no UI framework beyond
Tailwind and small headless primitives; icons from `lucide-react`; accessible
(focus rings, aria-live for status changes, colour never the only signal: pair
colours with text/icons). Responsive down to 1024px (desktop-first).
All copy uses "customers". Environment config via `/config.json` generated at
deploy time (API base is relative `/api`, so no secrets or URLs are baked into the bundle).

---------------------------------------------------------------------------
## 12. Deployment runbook (root creds on the laptop, CLI only)

Prerequisites on the laptop: AWS CLI v2, Docker Desktop (running), Node 20+,
Python 3.12, `jq`, `zip`. Credentials via a named CLI profile (not in repo).
```
export AWS_PROFILE=<root-profile>   # configured in ~/.aws outside the repo
export AWS_REGION=ap-south-1
```
`deploy/deploy.sh` (idempotent; prints each command before running; each
mutating step asks `Proceed? (yes/no)` unless `--yes`):
0. `preflight.sh`: shows `sts get-caller-identity`; requires the user to type
   the account ID; checks tools; calls Bedrock Converse with `MODEL_ID`
   (prints exact error if access/profile issue); checks AgentCore availability
   with a read-only call; checks for secrets in the working tree.
1. Deploy `00-base.yaml`.
2. `docker buildx build --platform linux/arm64 ... --push` to the ECR repo
   (ECR login via `aws ecr get-login-password | docker login ...`).
3. Zip and upload the API Lambda package to the artifacts bucket.
4. Deploy `10-app.yaml` with parameters (image tag = git SHA or timestamp).
5. Build the frontend (`npm ci && npm run build`), write `config.json`, sync to
   the frontend bucket, create a CloudFront invalidation.
6. `seed_portfolio.sh`: put the owner's account ID into `portfolios`.
7. `smoke_test.sh`: `GET /api/health`; create a job for the owner's account via
   the API; poll until terminal; presign and download the `.pptx`; open it with
   python-pptx and assert slide count equals the expected count, that the
   coverage slide exists, and print which sections were insufficient.
8. Print the CloudFront URL.

`deploy/teardown.sh`: shows what will be removed (stack names, bucket names,
ECR image count), requires typing the stack prefix, then: empty the outputs,
frontend and artifacts buckets; delete the app stack and wait; delete ECR
images; delete the base stack and wait; verify with `describe-stacks` that
both are gone; list any leftover resources tagged `Project=aivar-tam-aid`.
Never delete anything outside those resources.

---------------------------------------------------------------------------
## 13. Cost note (accepted by the owner)
Cost Explorer API calls cost money per paginated request; Bedrock and
AgentCore bill on usage; CloudFront/S3/DynamoDB/Lambda are negligible at test
volume. Still: cache Cost Explorer responses per job, cap months at 12, cap
accounts at 20, cap model output tokens, and log an estimated per-run call count
in the job `events` (e.g. "Cost Explorer calls: 6").

---------------------------------------------------------------------------
## 14. Tests and acceptance criteria

Unit (pytest): error-mapping for each collector; normaliser with the four
fixtures; portfolio and account validation (21 IDs rejected, duplicates
rejected, outside-portfolio rejected, non-12-digit rejected); presign logic;
secret scan.

Integration (run by `smoke_test.sh`):
A1. Job completes with `status=succeeded` in the personal account with most
    APIs disabled.
A2. Deck opens in python-pptx; slide count equals the structure table (25, or
    fewer only where `deck-structure.md` permits collapsing two-slide
    sections).
A3. Coverage slide lists all 7 sources with truthful statuses.
A4. No slide contains an invented number: assert that every number in chart
    series and table cells traces back to `slide_data.json` (script compares).
A5. `MODEL_ID` change in env alone switches the model (no code edit).
A6. UI: the Live Run page shows changing content within 3 seconds of submit,
    never an empty screen; polling stops at terminal state.
A7. Download works from the UI; the presigned URL expires after 15 minutes.
A8. A request containing an account ID outside the portfolio returns 403.
A9. Repo contains no credentials (gitleaks passes); `.env` is not tracked.
A10. `teardown.sh` removes both stacks and leaves nothing tagged `aivar-tam-aid`.
A11. Nova Micro tool-calling test: 5 consecutive runs complete without needing
     more than the allowed fallbacks; if more than 20% of sections need
     fallback, switch `CODE_PROTOCOL=fenced` and re-test.

Visual QA: render the produced deck with LibreOffice on the laptop (not in the
sandbox) and eyeball every slide for overflow; compare UI screens with the mock.

---------------------------------------------------------------------------
## 15. Known risks and VERIFY list (resolve before coding the dependent part)

1. Nova Micro in ap-south-1: bare model ID vs inference profile ID. (preflight)
2. Nova Micro tool calling reliability with Strands; code quality at this size.
   Mitigations: helper library, per-section tasks, retries, fallback, fenced mode.
3. Code Interpreter: system interpreter identifier in ap-south-1; `writeFiles`/
   `readFiles` binary support; session timeout parameter; `import pptx` present.
4. `InvokeAgentRuntime` session ID minimum length; request timeouts when
   returning immediately.
5. CloudFormation property names for `AWS::BedrockAgentCore::Runtime`
   (lifecycle, environment variables, network configuration).
6. Region endpoints for Cost Optimization Hub, Trusted Advisor, Support, Cost Explorer.
7. Exact AWS error codes/messages when services are not enabled (Cost Explorer
   in a never-enabled account in particular); build the mapping from observed errors.
8. Template branding: the template's layouts bake in the customer's logo and a
   confidentiality footer (visible in the smoke-test render). Every generated deck
   will carry that branding. Confirm it is intended for this customer; for other
   customers a different template is needed (the skill is template-agnostic only
   if layout names are updated in `layouts.md` and the helpers).
9. python-pptx limits: no slide duplication, so slides come from layouts.
10. First real-data run may show table/chart overflow; tune `build_helpers.py`
    constants (it exposes `CONTENT_TOP`, `CONTENT_BOTTOM`) rather than the prompts.

---------------------------------------------------------------------------
## 16. Build order (stop and report after each phase)

1. Repo scaffold, `.gitignore`, `.env.example`, `settings.py`, secret scan. 
2. `00-base.yaml` + `preflight.sh`; run preflight (model + interpreter round trip of the template).
3. Collectors + error mapping + normaliser + fixtures + unit tests (no AWS needed).
4. Run collectors locally against the personal account using an assumed read-only role (create the role stack first). Review the `slide_data.json`.
5. Deck agent + interpreter harness + fallback; produce a deck locally from fixtures through the real Code Interpreter. Review the .pptx.
6. Runtime container + `app.py` async pattern; deploy base + app stacks; invoke via the API.
7. Frontend (three pages), polling, results; connect to the API.
8. `deploy.sh`, `smoke_test.sh`, `teardown.sh`; full run; acceptance list in section 14.

Report after each phase: what was built, what was verified, and any VERIFY item that turned out different from this document.
