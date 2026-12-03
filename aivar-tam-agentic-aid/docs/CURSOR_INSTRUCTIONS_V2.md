# Aivar x TAM - Agentic Aid — implementation instructions for Cursor (v2)

**This document supersedes `CURSOR_INSTRUCTIONS.md` (v1).** Where the two
differ, v2 wins. v1 is kept only for history.

## How to use this document

1. Read it end to end before writing any code.
2. Build in the phase order of **section 22**. After each phase, run that
   phase's checks and stop to report.
3. **Do not guess.** Anything marked **VERIFY** must be confirmed against live
   AWS or Strands documentation before the dependent code is written. If the
   documentation contradicts this text, the documentation wins — and say so in
   your report.
4. Every design choice below is written as *what* to build and *why*. Do not
   silently "improve" a decision that has a stated reason. If you believe a
   reason is wrong, stop and raise it rather than changing the design.
5. Use the word **"customers"**, never the plural of the boto3 service-handle word, in all code, comments, UI
   copy, docs and deck text.
6. Never delete or overwrite anything in the owner's AWS account without an
   explicit confirmation prompt. Prefer reversible actions.

---------------------------------------------------------------------------
## 1. Objective

**Aivar x TAM - Agentic Aid** is a web app for AWS Technical Account Managers.

A TAM selects customer accounts from their own portfolio, picks a review
period, and gets back a downloadable Quarterly Business Review deck
(`.pptx`), generated from live AWS data and rendered into a branded template.
The aim is to remove the mundane preparation work from a QBR, not to remove
the TAM's judgment: the deck is a first draft they then edit.

**Current phase:** a test deployment in the owner's personal, standalone AWS
account. That account is not in an AWS Organization and most of the relevant
APIs are not enabled. The app must still run end to end and still produce a
deck. Everything that is missing must appear in the deck as clearly labelled
"Insufficient data", never as an error and never as an invented number.

**Target phase:** real customers, where the app reads a management (payer)
account and/or member accounts through a read-only role in each. The move from
test to target must be configuration and uncommenting, not redesign.

---------------------------------------------------------------------------
## 2. Non-negotiable constraints

| # | Constraint | Why |
|---|---|---|
| C1 | Region **ap-south-1** for everything deployable. | Owner's choice; also where their model access is. |
| C2 | Root credentials are used **only by the human, on their laptop, via an AWS CLI profile**, to deploy and tear down. They appear in no file, env file, template, image, Lambda, log or commit. | Root is the highest-value secret in the account. A leaked repo or image must not expose it. |
| C3 | The deployed app reads customer data **only** by assuming a pre-created, least-privilege **read-only role** via STS. | Limits blast radius to read-only and matches the real deployment. |
| C4 | Everything is created by **CloudFormation** (two stacks) and removed by one teardown script. | Personal account; must be trivially reversible. |
| C5 | Model is **`amazon.nova-micro-v1:0`**, switchable by the single env var `MODEL_ID`. | Only model currently available; Sonnet/Opus later with no code edit. |
| C6 | The model **writes the python-pptx code**; the deck is built **inside the AgentCore Code Interpreter**. | Owner's explicit decision. |
| C7 | A deck is **always** produced. Missing data becomes an "Insufficient data" slide. | Most APIs are disabled in the test account; a failed run teaches nothing. |
| C8 | Login-free now, with a clean **Cognito seam**. A TAM only ever sees their own portfolio. | Real deployment is multi-TAM. |
| C9 | The UI is **never blank** while work is running: progress by polling every 2 s. | Owner requirement. |
| C10 | No destructive action without an explicit confirmation prompt; log every AWS action. | Organisation policy: auditable, reversible, human-approved. |
| C11 | **Numbers in the deck come from code, never from the model.** The model may only reference pre-computed facts by ID and write qualitative sentences that contain no digits. | A small model will hallucinate figures. A QBR with a wrong number is worse than no QBR. |
| C12 | **The code decides the visual form** of each section (chart, table, KPI or text), not the model. | Left free, a model charts everything. Not every row of data deserves a visual. |
| C13 | **Layout correctness is enforced in code**, not asked for in the prompt. | The model cannot see the rendered slide, so it cannot judge overflow. |
| C14 | The portfolio is **provisioned by an administrator**. A TAM can never type an arbitrary account ID and have the app assume a role in it. | Confused-deputy: a server-side ExternalId lookup keyed on user input would let a TAM reach a customer they do not serve. |

---------------------------------------------------------------------------
## 3. Architecture

```
Browser (React SPA)
   │  HTTPS, same origin
   ▼
CloudFront ──/*─────────► S3 (private, OAC)      static frontend
     └─────/api/*───────► API Gateway (HTTP API)
                              │   [later: Cognito JWT authorizer]
                         Lambda "api"  (role: api-role)
                              │  1. resolve tam_id (fixed now, JWT claim later)
                              │  2. load the TAM's portfolio from DynamoDB
                              │  3. validate the request against that portfolio
                              │  4. create the job row
                              │  5. InvokeAgentRuntime, return 202 at once
                              ▼
                 AgentCore Runtime (ARM64 container, role: runtime-role)
                   async task runs the pipeline:
                     a) VALIDATE   mode, identity, organization membership
                     b) COLLECT    deterministic boto3, fan-out,
                                   EXECUTION_MODE = threads | microvm
                     c) NORMALISE  canonical tables → facts → profiles → slide data
                     d) BUILD      Strands agent writes python-pptx snippets
                                     └─► AgentCore Code Interpreter session
                     e) PUBLISH    .pptx → S3, presigned on demand
                     f) progress written to DynamoDB at every step
   ▲
   │ GET /api/jobs/{id} every 2 s
DynamoDB: jobs, portfolios, customers      S3: outputs (private)
```

**Reasoning, decision by decision.**

1. **Collection and normalisation are plain Python, not the model.** Nova Micro
   has a 128K context and a 10K output cap. Numbers must come from code so they
   cannot be hallucinated, and a deterministic pipeline can be retried, unit
   tested and logged. The model does only what code does badly: compose the
   slide-building snippets and write short qualitative sentences.
2. **The long run happens inside the Runtime as an async task**, not in a worker
   Lambda. AgentCore Runtime supports `app.add_async_task(name)` and
   `app.complete_async_task(id)`; while a task is open the runtime reports
   `HealthyBusy` and the session is not reaped. Sessions run up to 8 hours;
   the default idle timeout is 15 minutes. So the API Lambda invokes and
   returns immediately, and work continues in a thread. Lambda's own 15-minute
   ceiling would not be enough for 20 accounts.
   Docs: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-long-run.html
3. **Progress lives in DynamoDB, not in the invoke response.** The browser polls
   the API Lambda. This survives page reloads and needs no WebSocket.
4. **The deck is built in the Code Interpreter** (C6). The Runtime uploads
   `template.pptx`, `build_helpers.py` and `slide_data.json` into the sandbox;
   the model's snippets run there; the Runtime reads `qbr.pptx` back.
5. **A fixed helper library instead of free-form python-pptx.** A small model
   writing long python-pptx scripts will be truncated or wrong. It writes short
   snippets that call one-call recipes. This still satisfies C6, inside a rail.
6. **A deterministic fallback** builds any section the model fails twice, so the
   deck always completes (C7).
7. **One credential seam.** All AWS reads go through `get_session_for(...)`, so
   switching from same-account test to member accounts with ExternalId touches
   one file.

---------------------------------------------------------------------------
## 4. Repository layout

```
aivar-tam-agentic-aid/
  README.md
  .gitignore                 # .env, .env.*, *.pem, *.key, dist/, node_modules/,
                             # .venv/, __pycache__/, out/, *.pptx EXCEPT assets/template.pptx
  .env.example               # placeholders only
  config/settings.py         # the only module that reads os.environ
  infra/
    00-base.yaml             # ECR repo + artifacts bucket
    10-app.yaml              # everything else
    20-customer-readonly.yaml  # given to customers; creates the read-only role
  deploy/
    deploy.sh teardown.sh preflight.sh seed_portfolio.sh smoke_test.sh
  backend/api/
    handler.py portfolio.py jobs.py validate.py models.py requirements.txt
  agent/
    Dockerfile requirements.txt app.py
    pipeline/
      orchestrator.py progress.py session_factory.py identity.py
      collectors/
        base.py registry.py cost_explorer.py commitments.py cost_opt_hub.py
        trusted_advisor.py support_cases.py inventory.py iam_security.py
      execution/
        threads.py microvm.py            # two EXECUTION_MODE backends
      normalise/
        schema.py canonical.py slide_data.py facts.py profile.py fixtures/
      build/
        deck_agent.py interpreter.py fallback.py prompts.py plan.py
      publish.py
    skills/                  # copy of /skills baked into the image
    tests/
  frontend/                  # Vite + React + TypeScript + Tailwind
  skills/qbr-deck-builder/   # source of truth (provided, updated in v2)
```

**Stack choice.** Python 3.12 for backend and agent, because boto3, Strands,
python-pptx and the AgentCore SDK are all Python. React + Vite + TypeScript +
Tailwind for the SPA, because the static output fits S3 + CloudFront, the UI is
a handful of components, and Tailwind makes the token system in section 18
exact and cheap to apply.

---------------------------------------------------------------------------
## 5. Configuration and secrets

`config/settings.py` is the only place that reads environment variables.
Nothing else calls `os.environ`.

`.env.example` — placeholders only; the real `.env` is git-ignored:

```
AWS_REGION=ap-south-1
MODEL_ID=amazon.nova-micro-v1:0        # later: a Sonnet/Opus model or profile ID
MODEL_REGION=ap-south-1
SKILL_MODE=inline                      # inline | plugin        (section 16.2)
CODE_PROTOCOL=tool                     # tool | fenced          (section 16.5)
EXECUTION_MODE=threads                 # threads | microvm      (section 12)
STACK_PREFIX=aivar-tam-aid
READONLY_ROLE_NAME=AivarTAM-ReadOnly-Review
RUNTIME_ROLE_NAME=aivar-tam-aid-runtime-role
MAX_ACCOUNTS=20
MICROVM_CAP=20
THREAD_POOL_WORKERS=6
PER_ACCOUNT_REGION_CAP=4
COLLECT_DEADLINE_SECONDS=600
MAX_MONTHS=12
DEFAULT_TAM_ID=tam-test-001            # test mode only; replaced by the Cognito sub
# EXTERNAL_ID_PARAM_PREFIX=/aivar-tam-aid/external-id   # later, member accounts
```

Rules:
- **No AWS access keys anywhere in the repo.** Locally the human exports an AWS
  CLI profile that lives in `~/.aws`, outside the repo.
- Add a pre-commit hook and a CI step running `gitleaks`; fail on any match.
- Scripts refuse to run if `AWS_ACCESS_KEY_ID` appears in a tracked file.
- Model ID and region are read only from `settings`.
- Nothing secret is ever put in a CloudFormation parameter's default, a
  container env var, a log line, or a prompt.

**VERIFY (preflight):** Nova Micro in ap-south-1 may need an inference profile
ID (such as an `apac.`-prefixed ID) rather than the bare model ID. `preflight.sh`
must call Converse with the configured `MODEL_ID` and print the exact error.

---------------------------------------------------------------------------
## 6. Identity, portfolio and tenancy

### 6.1 Who the caller is

`tam_id` is the Cognito **`sub`** claim. It is created by Cognito at sign-up,
not by our code at runtime. Why: there is no ID scheme to invent or keep
unique, and the API Gateway JWT authorizer hands the Lambda a claim the browser
cannot forge.

`backend/api/portfolio.py` exposes one function:

```python
def get_caller(event) -> Caller:     # Caller(tam_id, customers: list[CustomerRef])
```

- **Now (login-free):** returns `settings.DEFAULT_TAM_ID` and loads that TAM's
  portfolio rows.
- **Later (Cognito):** reads `event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"]`.
  Nothing else in the codebase changes. Leave the Cognito user pool, the JWT
  authorizer and the route authorizer attachment in `10-app.yaml` as a clearly
  marked commented block.
- **VERIFY:** that an HTTP API JWT authorizer passes claims at
  `requestContext.authorizer.jwt.claims` for the payload format you configure.

Self-sign-up must be **disabled** on the user pool. Users are created by an
administrator. Why: sign-up plus self-served portfolios equals C14's
confused-deputy hole.

### 6.2 The portfolio is provisioned, not typed

A TAM **selects** accounts from a list the server already holds. The UI never
accepts a free-typed account ID that is not in the portfolio, and the server
re-validates every ID on every request regardless of what the UI did.

Why this matters concretely: the ExternalId for a customer is looked up
server-side by customer ID. If a TAM could name any account, they could make
the app assume a role in a customer they do not serve, using our agent's
identity. The portfolio is the authorisation boundary.

### 6.3 DynamoDB schema

**Table `portfolios`** — who may review what.

| Attribute | Type | Notes |
|---|---|---|
| `tam_id` (PK) | S | Cognito `sub`; `DEFAULT_TAM_ID` in test mode |
| `customer_id` (SK) | S | stable slug, e.g. `cust-acme` |
| `customer_name` | S | display name |
| `management_id` | S | 12 digits, or absent when the customer has no organization |
| `member_account_ids` | SS or L | the member accounts this TAM may review |
| `updated_at`, `updated_by` | S | audit |

**Table `customers`** — per-customer secrets *references* (never the secrets).

| Attribute | Type | Notes |
|---|---|---|
| `customer_id` (PK) | S | |
| `external_id_param` | S | an SSM Parameter Store path, e.g. `/aivar-tam-aid/external-id/cust-acme`. **The ExternalId value is never stored in this item.** |
| `readonly_role_name` | S | defaults to `settings.READONLY_ROLE_NAME` |
| `notes` | S | no PII |

**Table `jobs`** — one row per run (schema in section 10.4).

Why two tables: the portfolio is read on every request and is not sensitive;
the ExternalId is a security credential with a different lifecycle and a
different blast radius. Keeping them apart lets the API Lambda read portfolios
without any permission to reach ExternalIds at all — only the Runtime role can
read the SSM parameters.

### 6.4 Test mode

`seed_portfolio.sh` writes one `portfolios` row for `DEFAULT_TAM_ID` holding
the owner's own account ID as a single member and no `management_id` (the
account is standalone). Why no management ID: the owner's account is not in an
organization, so Mode 1 (section 8) cannot be live-tested there.

---------------------------------------------------------------------------
## 7. IAM design

Four identities. Use **fixed role names** so trust policies can name ARNs
without CloudFormation circular references, and so customers can create the
role from a template with no per-customer configuration.

### 7.1 Runtime execution role — `aivar-tam-aid-runtime-role`

This is **the agent's identity**. It is the principal that customers trust.
The name is fixed and must be stated in customer onboarding documents.

- Trust: `bedrock-agentcore.amazonaws.com`. **VERIFY** the exact trust policy
  and the baseline permissions in the AgentCore Runtime IAM documentation.
- Permissions:
  - ECR image pull, CloudWatch Logs, X-Ray per AgentCore docs.
  - `bedrock:InvokeModel`, `InvokeModelWithResponseStream`, `Converse` on the
    configured model or inference-profile ARNs only.
  - AgentCore Code Interpreter actions (`StartCodeInterpreterSession`,
    `InvokeCodeInterpreter`, `StopCodeInterpreterSession`,
    `GetCodeInterpreterSession`). **VERIFY** the exact action names.
  - `sts:AssumeRole` scoped to `arn:aws:iam::*:role/${READONLY_ROLE_NAME}` —
    the fixed role name is what makes this wildcard acceptable; it cannot
    assume anything else.
  - `ssm:GetParameter` on `/aivar-tam-aid/external-id/*` (member mode only).
  - `dynamodb:GetItem/PutItem/UpdateItem` on the jobs table.
  - `s3:PutObject` on the outputs bucket, prefix `jobs/*`.
  - In microVM mode: `states:SendTaskSuccess`, `states:SendTaskFailure`.

### 7.2 Read-only review role — `AivarTAM-ReadOnly-Review`

The only identity that ever reads customer data. One per account that is
reviewed (management and/or member). Name configurable by
`READONLY_ROLE_NAME`, but the same in every account of a deployment.

**Trust policy, same-account test:**

```yaml
Principal:
  AWS: arn:aws:iam::<ACCOUNT_ID>:root
Condition:
  ArnEquals:
    aws:PrincipalArn: arn:aws:iam::<ACCOUNT_ID>:role/aivar-tam-aid-runtime-role
```

Account-root principal plus a `PrincipalArn` condition avoids the circular
reference between the two roles while still restricting the trust to exactly
one principal.

**Trust policy, member/management accounts (uncomment in `20-customer-readonly.yaml`):**

```yaml
# Principal:
#   AWS: arn:aws:iam::<AGENT_ACCOUNT_ID>:role/aivar-tam-aid-runtime-role
# Condition:
#   StringEquals:
#     sts:ExternalId: <UNIQUE_PER_CUSTOMER_EXTERNAL_ID>
```

`<AGENT_ACCOUNT_ID>` is the account the app is deployed into. It differs
between the owner's personal deployment and any organisation deployment, so it
is a template **parameter**, never a hard-coded value.

**Permissions — least privilege, NOT the `ReadOnlyAccess` managed policy.**
Inline policy allowing exactly:

```
ce:Get*, ce:List*, ce:Describe*
savingsplans:Describe*
cost-optimization-hub:List*, cost-optimization-hub:Get*
trustedadvisor:List*, trustedadvisor:Get*
support:DescribeTrustedAdvisor*, support:DescribeCases, support:DescribeSeverityLevels
ec2:DescribeInstances, ec2:DescribeRegions
rds:DescribeDBInstances, rds:DescribeDBClusters
eks:ListClusters, eks:DescribeCluster
elasticache:DescribeCacheClusters, elasticache:DescribeReplicationGroups
iam:GetAccountSummary, iam:GetAccountPasswordPolicy,
iam:GenerateCredentialReport, iam:GetCredentialReport, iam:ListAccountAliases
organizations:DescribeOrganization, organizations:ListAccounts
sts:GetCallerIdentity
```

`organizations:*` is needed for the Mode 1 validation in section 8.4. It is
harmless in a member account: `DescribeOrganization` works from any account in
an organization, `ListAccounts` is refused outside the management account, and
the code treats that refusal as information rather than as an error.

**VERIFY** every action name against the Service Authorization Reference before
finalising. Add any read action a collector genuinely needs; add nothing more.
`MaxSessionDuration: 3600`.

### 7.3 API Lambda role — `${STACK_PREFIX}-api-role`

Basic Lambda logging; DynamoDB read/write on `jobs`, read on `portfolios`;
`bedrock-agentcore:InvokeAgentRuntime` on the runtime ARN; `s3:GetObject` on
the outputs bucket to presign. **No** `sts:AssumeRole`, **no** access to
`customers` or to SSM. The API Lambda must not be able to reach customer data
even if it is compromised.

### 7.4 The human

Root is used only to run `deploy.sh` and `teardown.sh`. Both scripts print
`sts get-caller-identity` and require the operator to type the account ID
before any mutating step. The README advises deleting any root access keys
after testing — advice, not enforcement.

### 7.5 Credential acquisition — the one seam

`agent/pipeline/session_factory.py`:

```python
import boto3, time, threading
from config import settings

_cache: dict[str, tuple[boto3.Session, float]] = {}
_lock = threading.Lock()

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

def get_session_for(account_id: str, tam_id: str, customer_id: str) -> boto3.Session:
    """The ONLY place that decides how credentials for an account are obtained."""
    with _lock:
        hit = _cache.get(account_id)
        if hit and hit[1] - time.time() > 300:      # refresh when under 5 minutes left
            return hit[0]
    session_name = f"tam-{tam_id}"                  # appears in the customer's CloudTrail
    role_arn = f"arn:aws:iam::{account_id}:role/{settings.READONLY_ROLE_NAME}"

    # ---- TEST MODE (same account): no ExternalId ----
    sess = _assume(role_arn, session_name)

    # ---- MEMBER MODE: uncomment, and delete the line above ----
    # external_id = lookup_external_id(customer_id)   # SSM, server-side only
    # sess = _assume(role_arn, session_name, external_id)

    with _lock:
        _cache[account_id] = (sess, time.time() + 3600)
    return sess
```

Notes:
- "Credentials cached per account for the run" means exactly this cache: one
  `AssumeRole` per account per job, refreshed if under five minutes remain.
  A boto3 `Session` is **not** a worker; many tasks share one session.
- `lookup_external_id` reads SSM using the path from the `customers` table. It
  must never accept a value that came from the browser or from the model.
- Log every AssumeRole without secrets: account ID, role name, TAM ID, time.

---------------------------------------------------------------------------
## 8. Input modes and validation

This section is the heart of v2. Implement it exactly.

### 8.1 The form

One **optional** management-account field, plus up to `MAX_ACCOUNTS` (20)
member-account fields. Both are populated by selection from the TAM's
portfolio, not by free typing.

### 8.2 Exactly two modes

| Mode | Management field | Member fields | What happens |
|---|---|---|---|
| **1. Management + members** | filled | 1..20 | The management role supplies payer-scoped data (Cost Explorer, Savings Plans and RI, Cost Optimization Hub) for all members at once, filtered per account. Each member still gets its own read-only role assumption for per-account data. |
| **2. Members only** | empty | 1..20 | No payer data. Every source is collected per member account, including Cost Explorer per account. |

**Management filled, members empty → reject the run.** Return HTTP 400 with:
"Add at least one member account, or clear the management account field."
Why: there is nothing to review, and auto-discovering the organization's
accounts would expand the scope beyond what the TAM asked for and beyond what
their portfolio authorises.

**Both empty → reject** (400, "Select at least one account").

### 8.3 What Mode 1 actually buys

Mode 1 does **not** reduce the number of accounts the app must reach. The
management role cannot read inside member accounts — the only AWS mechanism
that would allow it is `OrganizationAccountAccessRole`, which is
administrator-level and would break C3. So:

- **Payer-scoped sources** (`cost`, `commitments`, `optimization`): one call
  set from the management account covers every member, filtered by
  `LINKED_ACCOUNT`.
- **Per-account sources** (`inventory`, `security`, `support`,
  `trusted_advisor`): still require the read-only role in each member account.

The gain is cost and latency on Cost Explorer: roughly 6 to 10 paid requests
per member become one paginated set for the whole organization. The read-only
role is still required in every member account, in both modes. State this
plainly in the onboarding document so customers are not surprised.

### 8.4 Validating the management field

Catching a member account ID typed into the management field is a real
requirement. Validate in four layers, cheapest first, and stop at the first
failure.

**(a) Shape — API Lambda, no AWS calls.**
12 digits (`^\d{12}$`); not equal to any member ID unless that account is
legitimately both (allowed: a management account may also be reviewed as a
member); no duplicate member IDs; member count between 1 and `MAX_ACCOUNTS`.

**(b) Portfolio — API Lambda, DynamoDB only.**
The management field may only hold a value equal to the `management_id` of a
customer in this TAM's portfolio. Every member ID must appear in that same
customer's `member_account_ids`. Mixing accounts from two customers in one run
is rejected (400, naming the offending IDs). Why: a QBR is per customer, and
one run must not blend two customers' data.

This layer alone makes the mistake nearly impossible from the UI, because the
management selector only lists management accounts. The next layer exists
because the server must not trust the UI, and because a portfolio row can be
wrong.

**(c) Live identity check — Runtime, after AssumeRole.**

```python
sess = get_session_for(management_id, tam_id, customer_id)
ident = sess.client("sts").get_caller_identity()
assert ident["Account"] == management_id        # the role really is in that account

org = sess.client("organizations").describe_organization()["Organization"]
master = org["MasterAccountId"]
```

`organizations:DescribeOrganization` **can be called from any account in an
organization** and returns the organization's management account ID
(`MasterAccountId`). Verified in the API reference:
https://docs.aws.amazon.com/organizations/latest/APIReference/API_DescribeOrganization.html

Outcomes:

| Result | Action |
|---|---|
| `MasterAccountId == management_id` | It is the management account. Continue. |
| `MasterAccountId != management_id` | Reject: "Account `X` is a member account. Its management account is `Y`." If `Y` is in this TAM's portfolio, offer a one-click correction in the UI. **Never substitute `Y` silently** — the TAM must confirm, because running against a different account is a different review. |
| `AWSOrganizationsNotInUseException` | The account is standalone. Reject Mode 1 and tell the TAM that Mode 2 (members only) is the right choice for this customer. |
| `AccessDeniedException` | The read-only role lacks `organizations:DescribeOrganization`. Report it as a role-configuration problem with the exact permission needed, not as a user error. |

**(d) Membership check — Runtime, management account only.**
`organizations:ListAccounts` is callable only from the management account or a
delegated administrator. Page through it and assert every member ID is present
and has `Status == "ACTIVE"`. List any that are not, and reject the run before
spending money on Cost Explorer.

Privacy: `DescribeOrganization` returns `MasterAccountEmail` and `ListAccounts`
returns each account's email and name. **Never** surface those in the UI, the
deck, logs or job events. Show account IDs and the portfolio's own customer
name only. They are personal data under GDPR and are not needed.

### 8.5 Test implication

The owner's account is standalone, so **Mode 1 cannot be live-tested** in it.
Only Mode 2 can. Cover Mode 1 with unit tests that mock
`describe_organization` and `list_accounts` for all four outcomes above, and
mark it as untested-against-AWS in the report.

---------------------------------------------------------------------------
## 9. CloudFormation

Two deployment stacks plus one template handed to customers. Two stacks
because an ECR repository holding images and an S3 bucket holding objects
cannot be deleted by CloudFormation unless they are emptied first; separating
them keeps teardown scriptable.

### 9.1 `infra/00-base.yaml` — stack `${STACK_PREFIX}-base`
- `AWS::ECR::Repository`: scan on push; lifecycle keeps the last 5 images.
- `AWS::S3::Bucket` "artifacts" for Lambda zips: private, SSE, public access
  blocked.
- Outputs: repository URI, artifacts bucket name.

### 9.2 `infra/10-app.yaml` — stack `${STACK_PREFIX}-app`

Parameters: `AgentImageUri`, `ArtifactsBucket`, `ApiLambdaKey`, `ModelId`,
`ModelRegion`, `ExecutionMode`, `PrefixName`, `DefaultTamId`.

Resources:

1. **S3 outputs bucket**: private, SSE-S3, public access blocked, lifecycle
   expiring objects after 7 days, `DeletionPolicy: Delete`.
2. **S3 frontend bucket**: private, reached only through a CloudFront Origin
   Access Control; bucket policy allows only that distribution.
3. **DynamoDB `jobs`**: PK `job_id` (S), on-demand, TTL attribute `expires_at`.
4. **DynamoDB `portfolios`**: PK `tam_id` (S), SK `customer_id` (S), on-demand.
5. **DynamoDB `customers`**: PK `customer_id` (S), on-demand.
6. IAM roles from section 7, with the fixed names.
7. **Lambda `api`**: python3.12, arm64, 256 MB, 30 s timeout.
8. **API Gateway HTTP API** with routes `GET /api/health`,
   `GET /api/portfolio`, `POST /api/jobs`, `GET /api/jobs/{job_id}`,
   `GET /api/jobs/{job_id}/download`, plus a commented Cognito JWT authorizer
   and user pool.
9. **`AWS::BedrockAgentCore::Runtime`** (the resource type exists in
   ap-south-1). `AgentRuntimeArtifact` takes `ContainerConfiguration` (we use
   a container) or `CodeConfiguration`. Set `AgentRuntimeName` matching
   `[a-zA-Z][a-zA-Z0-9_]{0,47}` so use underscores, `RoleArn`, network mode
   PUBLIC, a `LifecycleConfiguration` with `idleRuntimeSessionTimeout` 1800 and
   `maxLifetime` 28800, and the environment variables from section 5.
   **VERIFY the exact property names:**
   https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-runtime.html
10. **CloudFront distribution**: default behaviour to the frontend bucket via
    OAC with SPA fallback (403/404 to `/index.html`); an `/api/*` behaviour to
    the API Gateway origin with caching disabled and an origin request policy
    forwarding everything except `Host`. Same origin means no CORS to configure.
11. **Step Functions state machine** (section 12.3) and its **dispatcher
    Lambda** — created only when `ExecutionMode` is `microvm`, guarded by a
    CloudFormation `Condition`. Why conditional: the default test path is
    `threads`, and an unused state machine is clutter at teardown.
12. `AWS::Logs::LogGroup` per Lambda, 14-day retention.

Outputs: CloudFront URL, runtime ARN, outputs bucket, table names.

**Code Interpreter:** use the AWS-managed **system** interpreter; no stack
resource is needed. **VERIFY** the system identifier and its availability in
ap-south-1. If it is unavailable, add
`AWS::BedrockAgentCore::CodeInterpreterCustom` (the type exists;
`NetworkConfiguration.NetworkMode` accepts `PUBLIC | SANDBOX | VPC`) with
`SANDBOX`, which needs no internet, and pass its ID in the environment.

Tag every resource `Project=aivar-tam-aid`, `Owner=<owner>`,
`Environment=test`, `Managed-By=cloudformation`, so teardown can be audited.

### 9.3 `infra/20-customer-readonly.yaml` — handed to customers
See section 19.

---------------------------------------------------------------------------
## 10. Backend API

### 10.1 `GET /api/health`
Returns `{status, model_id, execution_mode, max_accounts}`. The UI shows the
model name so a tester can see at a glance whether Nova or Sonnet is live.

### 10.2 `GET /api/portfolio`
Returns the caller's customers:

```json
{"tam_id": "...", "customers": [
  {"customer_id": "cust-acme", "customer_name": "Acme",
   "management_id": "111111111111",
   "member_account_ids": ["222222222222", "333333333333"]}
]}
```

The UI renders only these. No other account may appear anywhere.

### 10.3 `POST /api/jobs`

Body:

```json
{"customer_id": "cust-acme",
 "management_id": "111111111111",      // optional, may be null or ""
 "member_account_ids": ["2222...", "3333..."],
 "period": {"start": "2026-07", "end": "2026-09"},
 "customer_name": "Acme"}
```

Validation, in `backend/api/validate.py`, in this order, returning the first
failure with a precise message and the offending IDs:

1. `customer_id` belongs to the caller's portfolio (else 403).
2. Shape and portfolio checks — section 8.4 layers (a) and (b).
3. Mode resolution: `mode = 1 if management_id else 2`; management-only is
   rejected 400.
4. Period: month-aligned, entirely in the past, at most `MAX_MONTHS` months.
5. `customer_name`: 1 to 80 characters, control characters stripped.

On success: write the job row, call `InvokeAgentRuntime` with
`{job_id, tam_id, customer_id, mode, management_id, member_account_ids, period, customer_name}`,
return `202 {"job_id": ...}`. `runtimeSessionId` is a UUID-based string of at
least 33 characters — **VERIFY** the minimum in the InvokeAgentRuntime
reference. Wrap the invoke in try/except: on failure, mark the job `failed`
with a safe message rather than returning a stack trace.

The live Organizations checks of layers (c) and (d) run in the Runtime, not
here, because they need the assumed role. They surface in the job's first
step, and a failure there sets `status=failed` with a `validation` error code
so the UI can send the TAM back to the form with the message.

### 10.4 Job row

```
job_id, tam_id, customer_id, customer_name, mode (1|2),
management_id|null, member_account_ids[], period{start,end},
status:  queued|running|succeeded|failed,
stage:   validate|collect|normalise|build|publish|done,
percent: 0..100, heartbeat_at, created_at, expires_at (TTL +7 days),
steps:   [{key, label, state: pending|running|done|warn|failed, detail}],
sources: {"<source_key>": {status: ok|insufficient|denied|error,
                           reason, per_account: {"<id>": "ok|..."}}},
events:  [{t, level, msg}]        # last 100, human readable, no secrets or ARNs
result:  {s3_key, slide_count, insufficient_sections[], build_mode: model|mixed|fallback,
          visual_ratio, ce_request_count}
error:   {code, message}          # safe message only
```

### 10.5 `GET /api/jobs/{job_id}`
Returns the row, but only if its `tam_id` equals the caller's; otherwise 404
(not 403 — do not confirm that another TAM's job exists). If `status` is
`running` and `heartbeat_at` is older than 180 seconds, return
`status: "stalled"` in the response without modifying the row.

### 10.6 `GET /api/jobs/{job_id}/download`
Returns `{url}`: a presigned S3 GET valid for 15 minutes, with
`ResponseContentDisposition` set to an attachment and a safe filename. Only
when the job succeeded.

Logging everywhere: structured JSON; never log credentials, session tokens or
assumed-role ARNs. Account IDs may be logged — they are the portfolio.

---------------------------------------------------------------------------
## 11. Agent runtime container

### 11.1 Image
Base `public.ecr.aws/docker/library/python:3.12-slim`. The image **must be
ARM64** — an AgentCore Runtime requirement. Install `strands-agents`,
`bedrock-agentcore`, `boto3`, `pydantic`. Copy `agent/`, `skills/`, `config/`.
Expose 8080. Entry `python app.py`. Build:

```
docker buildx build --platform linux/arm64 -t <ECR_URI>:<tag> --push .
```

### 11.2 `app.py`

```python
from bedrock_agentcore import BedrockAgentCoreApp
app = BedrockAgentCoreApp()

@app.entrypoint
def handler(payload, context):
    task_id = app.add_async_task("qbr_pipeline")
    threading.Thread(target=_run, args=(payload, task_id), daemon=True).start()
    return {"accepted": True, "job_id": payload["job_id"]}
```

`_run` wraps `orchestrator.run(payload)` in try/except/finally: any unhandled
exception sets the job to `failed` with a safe message, and
`app.complete_async_task(task_id)` is always called. Guard with a per-job lock
so a duplicate invoke does not run the same job twice.

### 11.3 Progress

`progress.py` exposes `step(key).start() / .done(detail) / .warn(detail) /
.fail(detail)` and `event(level, msg)`. Each call is one DynamoDB `UpdateItem`
that also refreshes `heartbeat_at`. A background ticker refreshes
`heartbeat_at` every 20 seconds while the model is thinking, so a slow model
is never mistaken for a stall.

Percent weights: validate 5, collect 40, normalise 10, build 35, publish 10.

Step labels, shown verbatim in the UI:

1. "Checking access and account setup"
2. "Collecting cost and commitments"
3. "Collecting optimization and Trusted Advisor"
4. "Collecting support cases"
5. "Collecting inventory and security posture"
6. "Normalising data and computing facts"
7. "Writing the deck"
8. "Publishing your file"

---------------------------------------------------------------------------
## 12. Collection

### 12.1 The unit of work

A **task** is one source for one account — and for inventory, one source for
one account in one region, because inventory APIs are regional. Tasks are
independent and each returns a status envelope rather than raising.

`collectors/base.py`:

```python
@dataclass
class Result:
    status: Literal["ok", "insufficient", "denied", "error"]
    data: dict | None = None
    reason: str = ""
    how_to_enable: str = ""
    per_account: dict[str, str] = field(default_factory=dict)
    duration_ms: int = 0

def guarded(source_key, how_to_enable, fn) -> Result:
    """Run fn(); map known AWS errors to a status. NEVER raises."""
```

Error mapping — match on `ClientError.response["Error"]["Code"]` first, then on
message substrings. **VERIFY the real shapes during the first run in the
personal account** and keep a unit test for each mapping:

- `AccessDeniedException` / `AccessDenied` / `UnauthorizedOperation`: if the
  message contains "not enabled", "not enrolled" or "opt in" → `insufficient`;
  otherwise → `denied`.
- `SubscriptionRequiredException` (Support, Trusted Advisor) → `insufficient`
  with the support-plan wording from `references/insufficient-data.md`.
- `DataUnavailableException` (Cost Explorer coverage and utilization) →
  `insufficient`.
- `OptInRequired` / `AuthFailure` for a region → skip that region and record it
  in `per_account`.
- `ThrottlingException` / `TooManyRequestsException` → retried by botocore
  adaptive mode, then `error` (see 12.4).
- `AWSOrganizationsNotInUseException` → `insufficient` for organization-scoped
  sources.
- Anything else → `error` with a one-line safe reason.

User-visible reasons must be the fixed strings from
`references/insufficient-data.md`. Raw AWS messages go to logs only — they can
contain account names and other detail that does not belong in a deck.

### 12.2 The sources

| Key | Scope | Calls | Notes |
|---|---|---|---|
| `cost` | payer in Mode 1, per account in Mode 2 | Cost Explorer `get_cost_and_usage`, MONTHLY, `AmortizedCost`, grouped by `SERVICE` and by `LINKED_ACCOUNT`, filtered to the selected accounts | Paginate on `NextPageToken`. **Billed per paginated request.** Cache within a run; never call twice for the same window. |
| `commitments` | payer in Mode 1, per account in Mode 2 | `get_savings_plans_coverage`, `get_savings_plans_utilization`, `get_reservation_coverage`, `get_reservation_utilization`, `savingsplans:describe_savings_plans` | An account with no commitments is `insufficient` (no data), not an error. |
| `optimization` | payer in Mode 1, per account in Mode 2 | Cost Optimization Hub `list_recommendations`, paginated, `includeAllRecommendations=False` for the deduplicated view | Not enrolled → `insufficient`. |
| `trusted_advisor` | per account | Prefer the `trustedadvisor` client (list checks and recommendations); fall back to Support API `describe_trusted_advisor_checks` plus results | Needs a paid support plan → `insufficient`. Organization view exists but is **unverified**; do not depend on it. |
| `support` | per account | `support:describe_cases(includeResolvedCases=True, afterTime=...)`, paginated | Basic plan → `SubscriptionRequiredException` → `insufficient`. Quota is 5 operations per second per region and is not adjustable — rate-limit this collector explicitly. |
| `inventory` | per account × active region | `ec2:describe_regions`, then `describe_instances`, `rds:describe_db_instances` and clusters, `eks:list_clusters` and `describe_cluster`, `elasticache:describe_*` | Empty results are `ok` with zero rows, not `insufficient`. |
| `security` | per account | `iam:get_account_summary` (root MFA, root access keys), credential report (generate then poll with backoff), `get_account_password_policy` (`NoSuchEntity` is a **finding**, not an error) | |

**VERIFY** the correct regional endpoint for each service: some are served only
from `us-east-1`. Put each collector's client region in `settings` as a named
constant rather than reusing `AWS_REGION` blindly.

### 12.3 Execution modes

Collectors are written as **pure functions** so the execution backend can
change without touching them:

```python
def collect_payer(management_id: str, member_ids: list[str], ctx) -> dict
def collect_account(account_id: str, ctx) -> dict
```

Each writes its raw JSON to `s3://<outputs>/jobs/<job_id>/raw/<account>/<source>.json`
and returns a status summary. Why pure functions: the only difference between
running them in a thread and running them in their own microVM is who calls
them and where the result is collected.

**`EXECUTION_MODE=threads`** (default; v1 and all local testing)
A bounded `ThreadPoolExecutor` with `THREAD_POOL_WORKERS` (6) workers overall,
and a per-account semaphore of `PER_ACCOUNT_REGION_CAP` (4) so one account's
regional fan-out cannot starve the others. These two limits are independent:
with 6 workers and a cap of 4, a legal arrangement is 4 tasks on one account
and 2 on another, or 2+2+1+1, or any other split that respects both. Queue
accounts round-robin for fairness. Everything runs inside the Runtime
container, with no orchestrator and no extra cost.

**`EXECUTION_MODE=microvm`** (the real-world path)
One AgentCore microVM session per member account, plus one for the payer in
Mode 1, up to `MICROVM_CAP = 20` concurrent per-member sessions. At that cap
all 20 accounts run in a single wave: if one account takes about 10 minutes,
the whole collection takes about 10 minutes rather than the roughly 50 minutes
a cap of 4 would give. The payer session runs alongside, so Mode 1 uses up to
21 sessions.

This is within platform limits — 2,500 active sessions per account in non-US
regions, and 400 new container sessions per minute per endpoint — so the cap
is **our** choice, for cost control, not a platform ceiling.

MicroVM mode **requires an orchestrator**, because the Runtime cannot fan work
out to other microVMs by itself. Use **Step Functions Standard**:

```
Map (MaxConcurrency = MICROVM_CAP)
  └─ Task: dispatcher Lambda, integration pattern .waitForTaskToken
       → InvokeAgentRuntime with a per-account session ID and the task token
       → the worker runs collect_account(...) and then calls
         SendTaskSuccess (or SendTaskFailure) with the status summary
  Retry on transient errors; Catch converts a failure into an "error" status
  so one bad account never fails the whole run.
```

Standard, not Express, because the run exceeds five minutes.
`waitForTaskToken`, because the worker is asynchronous and the state machine
must wait for the real completion, not for the invoke to return. Note that the
built-in Step Functions AgentCore integration is for the request-response
harness (15-minute limit) and does **not** fit a container runtime doing long
async work.

Write `execution/threads.py` and `execution/microvm.py` behind one interface,
`run_tasks(tasks) -> dict[str, Result]`, so `orchestrator.py` does not know
which is in use.

### 12.4 Throttling, retries and deadlines

- Every boto3 client is built with
  `Config(retries={"mode": "adaptive", "max_attempts": 8})`. Adaptive mode adds
  client-side rate limiting on top of exponential backoff, which is what a
  fan-out across 20 accounts needs.
- After the pool drains, run **one final retry pass** over tasks whose status is
  `error` with a throttling cause, serially, with a fresh backoff. Why: a task
  that lost the race while 20 accounts hammered the same API often succeeds
  alone a minute later.
- `COLLECT_DEADLINE_SECONDS` (600) is a **per-account** deadline, not a budget
  for all accounts together. When it expires, stop waiting on that account and
  label its unfinished tasks `error: timed out`. Python threads cannot be
  killed, so the orchestrator stops waiting rather than stopping the work; the
  thread is left to finish and its late result is discarded.
- Record `duration_ms` for every task and log a per-source summary. There are
  no published latency figures for these APIs, so the caps above must be tuned
  from the data the first real runs produce.

---------------------------------------------------------------------------
## 13. Normalisation, facts and profiles

Four stages, each testable on its own.

### 13.1 Raw
Exactly what the API returned, per source and account, in S3 under
`jobs/<job_id>/raw/<account>/<source>.json`. Kept for audit and for debugging
the error mapping. Apply a short lifecycle (7 days, same as outputs); this is
customer data and should not linger.

### 13.2 Canonical tables
`normalise/canonical.py` turns raw responses into one flat table per source,
each row carrying an `account_id` column. Rules:
- Money is `Decimal`, never float. Rounding happens once, at formatting time.
- Months are UTC and ISO (`2026-07`).
- Missing is `None`, never `0` — a zero spend and an unavailable figure are
  different facts and must not merge.
- Every enum is normalised (`ok|warning|error`, severity names, instance
  families) so later code never string-matches on AWS wording.

### 13.3 Facts engine
`normalise/facts.py` computes, in plain Python, the statements the deck is
allowed to make:

```python
@dataclass(frozen=True)
class Fact:
    id: str            # "cost.mom_change"
    text: str          # "Spend rose 4.1% month over month, to $388.8K."
    value: Decimal | None
    unit: str          # "USD" | "%" | "count" | "days"
    direction: str     # "up" | "down" | "flat" | "none"
    source: str        # "cost"
    severity: str      # "info" | "watch" | "act"
```

Facts are produced by small, individually tested functions with explicit
thresholds — for example, a month-over-month change is `flat` under 2%, `watch`
from 2% to 10%, `act` above 10%. The thresholds live in one dictionary at the
top of the module so they can be tuned without hunting through code.

**This is how C11 is enforced.** The model receives the facts, not the raw
numbers, and:
- insight bullets may only contain numbers that appear in a fact's `text`;
- the model may add one qualitative sentence per section that contains **no
  digits at all**;
- a validator extracts every numeric token from the model's output and checks
  it against the allowlist built from the facts given to that call. A number
  that is not on the list is not a style problem, it is a hallucination: drop
  the sentence and substitute the fact text, and log a `warn` event.

### 13.4 Data profile
`normalise/profile.py` describes the *shape* of each section, so that both the
code and the model can reason about presentation without seeing the data:

```python
@dataclass
class Profile:
    has_data: bool
    row_count: int
    pages_needed: int        # ceil(row_count / ROWS_PER_SLIDE)
    truncated_count: int     # rows not shown anywhere
    series_count: int
    categories_count: int
    max_label_len: int
    period_points: int       # distinct time points
```

### 13.5 Slide-ready data
`normalise/slide_data.py` produces exactly what the deck needs: pivots, top-N
with an explicit "Other" bucket, pre-formatted strings (`$388.8K`, `+4.1%`),
and series arrays ready for a chart. It validates the whole object with
pydantic against `references/data-contract.md`. If a section fails validation,
that section becomes `error` — the job does not fail.

The section envelope:

```json
{"status": "ok|insufficient|denied|error",
 "reason": "", "how_to_enable": "",
 "profile": {...}, "facts": [...], "data": {...}}
```

A section is `ok` if at least one account returned data; `insufficient` if
every account reported not-enabled or no-data; `denied` or `error` otherwise.

Save `slide_data.json` to `jobs/<job_id>/slide_data.json`. It is the manifest,
the audit trail and the fixture for every test.

Unit tests must cover four fixtures: all-ok, all-insufficient (the expected
state of the owner's account), mixed, and malformed API responses.

### 13.6 What the model is given, and what it is never given

Given, per call: the system prompt, the skill text, one section's envelope
(status, facts, profile, slide-ready data), the slide plan for that section,
and the customer name and period.

Never given: raw API responses, credentials, role ARNs, account IDs belonging
to other customers, or anything from another section's raw data. The model
also cannot see a rendered slide — there is no renderer in the Code
Interpreter — which is exactly why section 14 enforces layout in code.

---------------------------------------------------------------------------
## 14. Visual selection and layout enforcement

### 14.1 Code chooses the form (C12)

`choose_form(profile, section_kind) -> "chart" | "table" | "kpi" | "text"`
lives in `build_helpers.py` and is called by the harness before the model is
asked for anything. The model may state a preference; the harness ignores it
when it conflicts. Rules:

| Condition | Form |
|---|---|
| `has_data` is false | `text` (or the insufficient slide) |
| `period_points < 3` and the section is a trend | `kpi` plus one sentence |
| `period_points >= 3` | `chart`, line or column |
| share of a total, `categories_count <= 5` | `chart`, doughnut |
| share of a total, `categories_count > 5` | top 5 plus "Other", then doughnut |
| categorical comparison, `categories_count` 2 to 8 | `chart`, bar |
| categorical comparison, `categories_count > 8` | `table`, top rows, paged |
| a grid of source × account | heatmap (a table with cell fills) |
| rows exist mainly for lookup or action | `table`, paged |
| one number against a target, and it is a headline | `kpi`, or a gauge for at most two per deck | 

Why in code: a model asked to choose will chart everything, and a chart of two
points or of thirty categories is worse than the sentence it replaced.

### 14.2 When not to draw a visual

Put this reasoning in the skill as well as in code, because the model should
understand the rule, not only obey it:

- Fewer than three data points is a sentence, not a chart.
- A table nobody will compare row to row is a lookup aid; leave it a table.
- Raw inventory lists, the full recommendations list and recent cases are
  reference material. Put them in an appendix at the end, not in the narrative.
- A visual with no takeaway is decoration. Every chart's slide title states the
  finding, for example "Spend rose 4.1%, driven by EC2", not "Monthly spend".
- Never draw anything from a single data point, and never from an
  `insufficient` section.

### 14.3 Budget
At most two visuals on a slide. Target 40% to 60% of slides carrying a visual;
`check_deck()` reports the ratio and warns outside that band. A wall of charts
is as unreadable as a wall of tables.

### 14.4 Native first
Everything is drawn with native python-pptx objects, so the TAM can edit it in
PowerPoint and it picks up the template theme:
- Charts: bar, column, line, pie, doughnut, area, scatter, radar, bubble.
- Heatmap: a table whose cells are filled from a colour ramp.
- Gauge: a doughnut with two segments.
- Progress bar: two rectangles.
- Rating chip: a rounded rectangle with a **text label**, never colour alone —
  colour alone fails accessibility and prints badly in greyscale.
- Timeline: a line with dated markers.

Known limits, so no time is wasted: python-pptx cannot insert SVG; there is no
native waterfall, treemap or sunburst; combined bar-and-line charts need
low-level XML; AWS architecture icons would need licensed asset files.

**Matplotlib is an optional fallback only.** Its presence in the Code
Interpreter is unverified, and a PNG is not editable, is fixed-resolution and
will not match the theme. Do not build anything that depends on it. If a
future visual genuinely cannot be done natively, add it behind a capability
check that degrades to a table.

### 14.5 Layout enforced in code (C13)
`build_helpers.py` must guarantee, without the model's help:
- **Text fits.** Titles wrap at roughly 30 characters per line in this
  template, not 45. Measure, shrink within the allowed range, wrap, and only
  then truncate with an ellipsis.
- **Nothing is dropped silently.** When rows do not fit, they page onto another
  slide via `slide_table_paged`, titled "(1 of N)". If rows are genuinely
  discarded, the slide says how many and `profile.truncated_count` records it.
- **Charts are formatted.** Number formats on axes and labels, thousands
  separators, currency where relevant, a limited palette with no repeated
  series colour, a legend only when there is more than one series, and data
  labels placed so negative values stay readable.
- **KPI tiles fit.** The value font shrinks to fit the tile; it never overflows.
- **Content stays inside the frame.** `CONTENT_TOP = 2.0`, `CONTENT_BOTTOM = 6.5`
  inches; nothing is placed outside, and nothing crosses the title band or the
  decorative bar on the right.
- **`check_deck()` is the gate.** It returns JSON listing: shapes outside the
  content area, text that was truncated, fonts below the 10 pt floor, titles
  that wrapped past two lines, empty placeholders, slides with more than two
  visuals, the visual ratio, and the slide count. The harness prints it and
  attempts one repair pass.

---------------------------------------------------------------------------
## 15. Deck structure

The deck follows `references/deck-structure.md`: cover, agenda, six sections
(Executive Overview, Engagements and Utilization, Financial Analysis,
Operational Analysis, Trusted Advisor Analysis, Support Analysis), then
recommendations and a close — with long reference tables moved to an appendix
per 14.2.

Rules the builder must respect:
- Every section always produces its slides, even with no data.
- A section whose data is `insufficient` produces the same slides, using
  `slide_insufficient`. The one exception: a two-slide section may collapse to
  a single insufficient slide (the affected pairs are listed in
  `deck-structure.md`).
- Account IDs appear in tables only, never in a title.
- The recommendations slide may cite only facts that exist in
  `slide_data.json`. If most sections are insufficient, it says so and lists
  which sources to enable.
- Every data slide carries a source footer naming the source and the period.
- Every data slide gets speaker notes: the facts used, and their source. This
  is what lets the TAM defend a number in the room.

---------------------------------------------------------------------------
## 16. The build stage

### 16.1 The agent

```python
from strands import Agent
from strands.models import BedrockModel

model = BedrockModel(model_id=settings.MODEL_ID,
                     region_name=settings.MODEL_REGION,
                     temperature=0.2, max_tokens=4096)
```

`max_tokens` stays well under Nova Micro's 10K output cap, and every task asks
for a short snippet. Low temperature because this is code, not prose.

### 16.2 Loading the skill

Two modes behind `SKILL_MODE`:

- **`inline`** (default, for Nova Micro): read `SKILL.md` plus
  `references/deck-structure.md`, `python-pptx-rules.md`,
  `insufficient-data.md`, `facts-and-insights.md` and a trimmed
  `data-contract.md`, and place them in the system prompt. Why: progressive
  skill loading requires the model to call a loading tool correctly, which a
  small model may not do reliably, and the combined text is only a few
  thousand tokens of a 128K window.
- **`plugin`** (for Sonnet or Opus):

  ```python
  from strands.vended_plugins.skills import AgentSkills
  plugin = AgentSkills(skills=["./skills/qbr-deck-builder"])
  agent = Agent(model=model, plugins=[plugin], tools=[run_python])
  ```

  The skill folder name must equal the `name:` in `SKILL.md`.
  Docs: https://strandsagents.com/docs/user-guide/sdk/plugins/skills/index.md

### 16.3 The Code Interpreter session

```python
from bedrock_agentcore.tools.code_interpreter_client import CodeInterpreter
ci = CodeInterpreter(settings.AWS_REGION)
ci.start()                                   # VERIFY: identifier for the system interpreter
ci.invoke("writeFiles", {...})               # template, helpers, slide_data.json
r  = ci.invoke("executeCode", {"code": code, "language": "python", "clearContext": False})
ci.stop()                                    # always in a finally block
```

**Binary handling.** The template is about 5 MB. Try the documented binary path
in `writeFiles` and `readFiles` first. If binary is unsupported, fall back to
base64 text in chunks, decoded inside the sandbox. Implement this as a tested
pair, `put_binary(path, data)` and `get_binary(path)`, and have `preflight.sh`
prove a round trip of the real template before any other work depends on it.
Confirm in the preflight that `import pptx` works in the sandbox; it is
documented as pre-installed, but do not assume.

Set the session timeout to at least 30 minutes (**VERIFY** the parameter) and
re-create plus re-upload if it expires mid-build.

### 16.4 The loop

1. Start one Code Interpreter session for the job.
2. Upload `template.pptx`, `build_helpers.py`, `data/slide_data.json`.
3. Build the slide plan in `build/plan.py`: for each section, the slides to
   build, and for each slide the form `choose_form` decided. The plan is code's
   output, not the model's.
4. For each section, send the model a short task: section name, the slides and
   their decided forms, that section's envelope (facts, profile, slide-ready
   data), and the recipe list. The model replies by calling `run_python` with a
   snippet of at most 40 lines.
5. After each call, ask the interpreter for `slide_count()` and compare it with
   the plan. A mismatch is a failure, even if no exception was raised.
6. On failure, feed the error back and allow two retries. Still failing →
   `fallback.py` runs the deterministic recipe for that section directly, and
   the job records `build_mode = mixed`.
7. At the end: `prune_empty_placeholders()`, then `check_deck()`. If there are
   issues, one repair attempt, then accept with a `warn` event recording them.
   `save_deck("qbr.pptx")`.
8. Read `qbr.pptx` back to the Runtime.

Chunking by section keeps each prompt small and keeps a failure local to one
section instead of losing the deck.

### 16.5 If tool calling proves unreliable
`CODE_PROTOCOL=fenced` is the fallback: skip Strands tool calling, tell the
model to reply with exactly one fenced `python` block, and have the harness
extract and execute it. Implement this only if `tool` mode fails acceptance
test A11.

### 16.6 Prompts

System prompt skeleton (the skill text is appended):

```
You write short Python snippets that build a PowerPoint using ONLY the helper
functions listed below. You call the tool run_python with the snippet.

You never invent numbers. Every number you write must appear in the FACTS you
were given. You may add at most one sentence per section in your own words,
and that sentence must contain no digits.

The form of each slide (chart, table, KPI or text) has already been decided and
is given to you. Build what is specified; do not substitute another form.

If a section's status is not "ok", call slide_insufficient with the reason you
were given, verbatim.

Keep each snippet under 40 lines. Reply with tool calls only.
```

Per-section message:

```
SECTION: {name}
SLIDES TO BUILD (in order, with the decided form): {plan}
FACTS (the only numbers you may use): {facts}
PROFILE: {profile}
DATA (slide-ready): {section_data}
CUSTOMER: {customer_name}   PERIOD: {period_label}
Build these slides now.
```

No account IDs from other customers, no credentials, no ARNs, no role names,
ever, in any prompt.

### 16.7 Publish
`publish.py` uploads to `s3://<outputs>/jobs/<job_id>/<safe_name>.pptx` with
SSE, then sets the job to `succeeded` with `slide_count`,
`insufficient_sections`, `build_mode` and `visual_ratio`. Filename:
`QBR_<customer-slug>_<period>.pptx`.

---------------------------------------------------------------------------
## 17. Insufficient data, end to end

The owner's account will have most of this missing: Cost Explorer possibly
disabled, no Savings Plans or RIs, Cost Optimization Hub not enrolled, Trusted
Advisor and Support limited by plan, no Organizations. Required behaviour:

- Every collector returns a `Result`; none raises.
- The normaliser marks the section `insufficient` with the fixed reason and
  how-to-enable text from `references/insufficient-data.md`.
- The deck is built with "Insufficient data" slides, and the coverage slide
  states each source's scope, status and reason.
- The UI marks the run "Completed with limited data" in amber, not failed, and
  shows the coverage heatmap.
- A run is `failed` **only** if: validation fails (section 8), the template
  cannot be opened, the interpreter session cannot be created, or the S3 upload
  fails. Nothing about missing customer data can fail a run.

---------------------------------------------------------------------------
## 18. Frontend

**Keep the current aesthetic.** The light, airy look from the supplied mock is
settled: do not restyle, do not add a dark mode, do not introduce a second
accent colour.

### 18.1 Mood
One large white rounded card on a soft grey page. Generous whitespace, thin
hairline borders, very soft shadows, a single blue hue family for data, tiny
uppercase labels, big bold numbers, pale tinted status chips. Uniform across
all three pages.

### 18.2 Tokens (Tailwind theme extension)
Values marked (measured) were sampled from the mock; the rest are estimates —
adjust by eye against the image.

```
page-bg      #EBEBEB → gradient to #F4F4F5      (measured corner)
card         #FFFFFF                             (measured)
tile-bg      #F6F8FA                             (measured)
hairline     #E4E4E4                             (measured)
ink          #111827    muted #6B7280
blue-ramp    #ECF0FB  #BCC9EE  #7591DF  #2850C7  (measured heatmap steps)
seg-dark     #4B70D7    seg-light #BCCAEB        (measured progress blocks)
chip-green   bg #E6F6EC text #1E8A3E   (estimate)
chip-red     bg #FDE8E8 text #C0392B   (estimate)
chip-amber   text #D98E04              (estimate)
chip-blue    bg #E8EEFB text #1E3A8A   (estimate)
radius       outer card 28px; tiles 14px; chips 8px; heat cells 8px
shadow       0 20px 60px rgba(0,0,0,0.08)
font         Inter 400/500/600/700; tabular numerals for KPIs
type         page title 20/600; section 22/600; KPI label 11/600 uppercase +0.06em;
             KPI value 36/700; body 14/400
```

### 18.3 Shell
Inside the card: hamburger, the product name **"Aivar x TAM - Agentic Aid"**
in semibold, centre tabs **New Review | Live Run | Results** (active is a soft
grey pill), and on the right a search icon, a bell, a profile chip (initials
"TAM", label "TAM", role "Test mode") and a settings icon. Search, bell and
settings render but do nothing yet. A hairline separates the bar from the
content. The card is centred, maximum width 1280px, generous padding.

### 18.4 Page 1 — New Review

Title "New quarterly review". Subtitle: "Choose the customers' accounts to
include."

**Customer selector** first: a dropdown of the TAM's customers from
`GET /api/portfolio`. Everything below depends on it. Why: a run belongs to one
customer, and this makes that structural rather than a rule to remember.

**Management account — explicitly optional.** This is a specific requirement.

- Label exactly: **"Management account (optional)"**.
- Helper text under the field: *"Leave this empty to review member accounts on
  their own. Adding it lets us pull cost data for every member in one go,
  which is faster and cheaper."*
- The empty state is a neutral placeholder — "Not using a management
  account" — in muted grey. It must never render in the error style, carry a
  red border, or show a required asterisk. A blank field is a legitimate
  choice (Mode 2), and an unmarked field reads as required.
- It is a **select**, listing only the `management_id` of the chosen customer,
  plus a "None" option. The TAM cannot type an arbitrary ID.
- A small **mode badge** sits beside it and updates live: "Mode 1 · management
  + members" or "Mode 2 · members only". Why: the TAM should see the
  consequence of the field before they submit, not discover it in the results.

**Member accounts**: the portfolio list as a table-card with a search box, a
visual Filter button, and rows of checkbox, account ID, alias and a muted "In
your portfolio" chip. Maximum 20 selectable, with "n of 20 selected" shown.

**Validation in the form**, matching section 8:
- Management selected with no members → the submit button is disabled and an
  inline message reads: "Add at least one member account, or clear the
  management account." Amber, not red: it is an incomplete form, not an error.
- Nothing selected → disabled, with "Select at least one account."

**Other fields**: customer name (prefilled from the portfolio, editable);
period (start and end month, defaulting to the last quarter); a read-only Model
chip from `/api/health`.

**Primary button** "Generate QBR" in #2850C7, 14px radius, disabled until
valid. On success, navigate to Live Run with the job ID in the URL.

A "What will be collected" card lists the seven sources as muted chips, and
greys out the payer-scoped ones when the management field is empty, so the
trade-off is visible.

**If the server rejects a management account** because it turns out to be a
member (section 8.4c), the UI returns to this page with an amber banner:
"Account X is a member account. Its management account is Y." If Y is in the
portfolio, offer a "Use Y instead" button that fills the field — never applied
automatically.

### 18.5 Page 2 — Live Run (never blank)

- Header tiles: **Elapsed** (mm:ss), **Stage**, **Sources done** (n/7),
  **Accounts** (n). Values 36px bold.
- **Progress bar** of eight blue-ramp segments: done #2850C7, running #7591DF
  with a subtle pulse, pending #ECF0FB, warn amber, failed red.
- **Stepper list** on the left: one bordered card per step with title, detail
  and a five-block mini progress on the right.
- **Live activity feed** on the right, newest first, from `events`, with
  skeleton shimmer until the first events arrive.
- Poll `GET /api/jobs/{id}` **every 2 seconds** while queued or running; back
  off to 5 seconds after two minutes; stop on a terminal state. Use
  `AbortController`, pause when the tab is hidden, show a "Reconnecting…" chip
  on network errors while keeping the last data on screen. On `stalled`, show
  an amber banner and a Refresh button.
- Render the stepper and shimmer immediately on submit, before the first poll
  returns.
- On `succeeded`, navigate to Results after 1.5 seconds with a success toast.

### 18.6 Page 3 — Results

- Header tiles: **Slides**, **Sources collected** (n/7), **Insufficient
  sections**, **Build mode**.
- **Download** button: calls `/download`, then triggers the browser download.
  States: idle, preparing, ready, expired. Show file name and size.
- **Data coverage heatmap**: rows are sources, columns are accounts, cells from
  the blue ramp — collected #2850C7, partial #7591DF, not available #ECF0FB
  with a thin amber outline, denied or error outlined in amber or red — with a
  legend reading Not available / Partial / Collected.
- **Section list** with a status chip each (Collected green, Limited data
  amber, Not collected grey, Error red) and the one-line reason when not ok.
- An amber banner when data was limited, explaining that unavailable sources
  are marked "Insufficient data" in the deck.
- Past runs for this TAM.
- No in-browser slide preview in v1 — rendering a PPTX needs a renderer the
  sandbox does not have. Keep a placeholder card saying so.

### 18.7 Engineering rules
React Router with three routes; TanStack Query for polling; Zustand or context
for the draft form; strict TypeScript; no UI framework beyond Tailwind and
small headless primitives; `lucide-react` icons; accessible (focus rings,
`aria-live` on status changes, colour never the only signal); desktop-first
down to 1024px. All copy says "customers". Runtime config comes from
`/config.json` written at deploy time; the API base is the relative `/api`, so
no URL or secret is baked into the bundle.

---------------------------------------------------------------------------
## 19. Customer onboarding

Ship `infra/20-customer-readonly.yaml` for customers to run in each account
they want reviewed — the management account and every member account.

Parameters:
- `AgentAccountId` — the account the app is deployed into. It differs between
  the owner's personal deployment and any organisation deployment, so it must
  never be hard-coded.
- `ExternalId` — unique per customer, issued by us, delivered out of band.
- `RoleName` — defaults to `AivarTAM-ReadOnly-Review`.

The template creates the role from section 7.2 with the member-mode trust
policy. For an organization, the customer can deploy it to every member at
once with CloudFormation StackSets.

The onboarding document must say plainly:
- The role is read-only and its exact permissions are listed.
- The role is needed in **every account to be reviewed**, including in Mode 1.
  The management account alone is not enough, because AWS gives a payer no
  read access inside its members.
- The role name must match exactly.
- The ExternalId must not be shared, and prevents a third party from using our
  agent's identity to reach their account.

---------------------------------------------------------------------------
## 20. Deployment and cost

### 20.1 Runbook
Laptop prerequisites: AWS CLI v2, Docker Desktop running, Node 20+, Python
3.12, `jq`, `zip`. Credentials through a named CLI profile outside the repo:

```
export AWS_PROFILE=<root-profile>
export AWS_REGION=ap-south-1
```

`deploy/deploy.sh` is idempotent, prints each command before running it, and
asks `Proceed? (yes/no)` before every mutating step unless `--yes` is passed:

0. `preflight.sh`: print `sts get-caller-identity` and require the operator to
   type the account ID; check tools; call Bedrock Converse with `MODEL_ID` and
   print the exact error on failure; check AgentCore availability with a
   read-only call; round-trip the real template through the Code Interpreter;
   confirm `import pptx` in the sandbox; scan the working tree for secrets.
1. Deploy `00-base.yaml`.
2. `docker buildx build --platform linux/arm64 … --push` to ECR.
3. Zip and upload the API Lambda package.
4. Deploy `10-app.yaml`.
5. Build the frontend, write `config.json`, sync to S3, invalidate CloudFront.
6. `seed_portfolio.sh`: write the test portfolio row.
7. `smoke_test.sh`: health; create a job; poll to a terminal state; presign and
   download; open the deck with python-pptx; assert the slide count, that the
   coverage slide exists, and print which sections were insufficient.
8. Print the CloudFront URL.

`deploy/teardown.sh`: list what will be removed, require the operator to type
the stack prefix, then empty the three buckets, delete the app stack and wait,
delete ECR images, delete the base stack and wait, confirm with
`describe-stacks`, and finally list anything still tagged
`Project=aivar-tam-aid`. It must never touch a resource outside that set.

### 20.2 Cost

Unit prices below are verified; the quantities are estimates and must be
re-measured from the first real runs. Log the actual Cost Explorer request
count in the job's events.

| Item | Per run |
|---|---|
| AgentCore Runtime | about $0.015 |
| Code Interpreter | about $0.005 |
| Nova Micro | under $0.01 |
| Cost Explorer, Mode 1 | about $0.10 (one paginated set at $0.01 per request) |
| Cost Explorer, Mode 2 | about $1.20 to $2.00 (6 to 10 requests per member) |
| microVM execution | adds about $0.15 to $0.20 |
| **Total, Mode 1, threads** | **about $0.15** |
| **Total, Mode 2, threads** | **about $1.30 to $2.20** |

Controls: cache Cost Explorer responses within a run, cap months at
`MAX_MONTHS`, cap accounts at `MAX_ACCOUNTS`, cap model output tokens, and
surface the estimated request count in the UI before the TAM submits.

---------------------------------------------------------------------------
## 21. Tests and acceptance

**Unit (pytest):** error mapping per collector; the four normaliser fixtures;
every facts function including threshold boundaries; the numeric validator
(a hallucinated number is caught and replaced); `choose_form` for every row of
the table in 14.1; validation — 21 IDs rejected, duplicates rejected,
out-of-portfolio rejected, non-12-digit rejected, management-only rejected,
mixed-customer rejected; the four Mode 1 Organizations outcomes with mocks;
presign logic; secret scan.

**Integration (`smoke_test.sh`):**

| # | Criterion |
|---|---|
| A1 | A job completes with `status=succeeded` in the personal account with most APIs disabled. |
| A2 | The deck opens in python-pptx and the slide count matches the plan. |
| A3 | The coverage slide lists all seven sources with truthful statuses. |
| A4 | **No invented numbers:** a script asserts every number in every chart series and table cell traces back to `slide_data.json`. |
| A5 | Changing `MODEL_ID` alone switches the model, with no code edit. |
| A6 | The Live Run page shows changing content within 3 seconds of submit and never a blank screen; polling stops at a terminal state. |
| A7 | Download works and the presigned URL expires after 15 minutes. |
| A8 | A request naming an account outside the portfolio returns 403. |
| A9 | A management-only request returns 400 with the exact message. |
| A10 | A member account ID placed in the management field is rejected with the "its management account is Y" message (mocked). |
| A11 | Nova Micro tool calling: five consecutive runs complete with fallbacks on no more than 20% of sections; otherwise switch to `CODE_PROTOCOL=fenced` and retest. |
| A12 | `check_deck()` reports no overflow, no font under 10 pt and no truncated text; the visual ratio is between 40% and 60%. |
| A13 | No table silently drops rows: a 40-row fixture produces paged slides totalling 40 rows. |
| A14 | gitleaks passes and `.env` is untracked. |
| A15 | `teardown.sh` removes both stacks and leaves nothing tagged `aivar-tam-aid`. |

**Visual QA:** render the deck with LibreOffice **on the laptop**, not in the
sandbox, and look at every slide. Compare the three UI pages against the mock.

---------------------------------------------------------------------------
## 22. VERIFY list

Resolve each before writing the code that depends on it. Report anything that
turns out different from this document.

1. Nova Micro in ap-south-1: bare model ID or an inference profile ID.
2. Nova Micro tool-calling reliability with Strands, and code quality at this
   size. Mitigations already in the design: helper library, per-section tasks,
   retries, deterministic fallback, fenced mode.
3. Code Interpreter: the system interpreter identifier in ap-south-1; binary
   support in `writeFiles` and `readFiles`; the session timeout parameter;
   `import pptx` present.
4. `InvokeAgentRuntime`: the minimum session ID length, and request timeout
   behaviour when the entrypoint returns immediately.
5. CloudFormation property names for `AWS::BedrockAgentCore::Runtime`.
6. Whether an HTTP API JWT authorizer passes claims at
   `requestContext.authorizer.jwt.claims` for the chosen payload format.
7. Regional endpoints for Cost Explorer, Cost Optimization Hub, Trusted Advisor
   and Support.
8. The exact AWS error codes and messages when a service is not enabled —
   especially Cost Explorer in an account where it was never switched on.
   Build the mapping from what is actually observed.
9. Whether Cost Explorer from a management account reliably returns per-member
   detail for every source we need, and whether Trusted Advisor's organization
   view is usable. Neither is assumed by the design.
10. Whether `$0.01` per paginated Cost Explorer request applies to the Savings
    Plans and RI reports as well, which changes the Mode 2 estimate.
11. Whether matplotlib exists in the Code Interpreter. The design does not
    depend on it; confirm before any fallback is written.
12. Template branding: the layouts bake in a customer logo and a
    confidentiality footer. Confirm that is intended. A different customer
    needs a different template, and the skill is only template-agnostic once
    `layouts.md` and the helpers are updated together.

---------------------------------------------------------------------------
## 23. Build order

Stop and report after each phase: what was built, what was verified, and any
VERIFY item that turned out differently.

1. Repo scaffold, `.gitignore`, `.env.example`, `settings.py`, secret scanning.
2. `00-base.yaml` and `preflight.sh`. Run the preflight: model access, and a
   Code Interpreter round trip of the real template.
3. Collectors, error mapping, canonical tables, facts, profiles, slide data,
   fixtures and unit tests. No AWS needed beyond the fixtures.
4. Validation: all four layers, with mocked Organizations responses for Mode 1.
5. Run the collectors locally against the personal account through the assumed
   read-only role (create the role stack first). Review `slide_data.json` by
   hand before trusting it.
6. Helper upgrades: paged tables, fit enforcement, `choose_form`, the native
   visual recipes, and a stronger `check_deck()`. Prove them against a
   40-row and a 1-row fixture.
7. Deck agent, interpreter harness and fallback. Produce a deck from fixtures
   through the real Code Interpreter and look at it.
8. Runtime container and the async entrypoint; deploy both stacks; invoke
   through the API.
9. Frontend: three pages, polling, results, the optional management field and
   its mode badge.
10. `deploy.sh`, `smoke_test.sh`, `teardown.sh`; a full run; the acceptance
    list in section 21.
11. Only then, and only if needed: `EXECUTION_MODE=microvm` with the Step
    Functions orchestrator.
