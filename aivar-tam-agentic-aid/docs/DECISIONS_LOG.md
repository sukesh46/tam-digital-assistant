# Decisions log (working notes for the v2 Cursor instructions)

## Settled by the owner
- Name: "Aivar x TAM - Agentic Aid". Use "customers", never the plural of the boto3 service-handle word.
- Region ap-south-1 only. Root creds only on laptop via CLI profile for deploy/teardown; never in repo/env/image.
- Deployed app assumes a pre-created read-only role (fixed name, least-privilege, e.g. AivarTAM-ReadOnly-Review); same-account test now, ExternalId/member-account code commented for later.
- Everything via CloudFormation (base + app stacks); teardown script with confirmations.
- Model now: amazon.nova-micro-v1:0 (MODEL_ID env switch); later Sonnet-5.5 / Opus-5.5. Model WRITES the code; deck built in AgentCore Code Interpreter (python-pptx).
- Reference deck: STD_SBR_Ingram_Template.pptx (assets/template.pptx), whole structure (25 slides). Branding (customer logo/footer baked into layouts) flagged.
- Login-free now, Cognito seam later; polling every 2s; 3 pages (New Review, Live Run, Results); Inter font, light airy UI per mock (measured blue ramp #ECF0FB #BCC9EE #7591DF #2850C7).
- Missing/unavailable data => "Insufficient data" slides + coverage slide; deck ALWAYS generated.
- Billing acceptable.
- TAM-only; TAMs pick accounts from THEIR portfolio (no free typing); server validates.
- Input form: ONE optional management-account field + up to 20 member fields (MAX_ACCOUNTS=20 config).
  - management present => payer worker fetches payer-scoped data (CE, SP/RI, COH) for all members; per-account workers do per-account calls.
  - management empty => per-member-only mode (CE per account; ~6-10 paid CE requests/account).
  - Open question (asked, unanswered): management filled but members empty => auto-discover via Organizations (cap) or require explicit members?
- Tables split across slides when >12 rows (helper `slide_table_paged`, titles "(1 of N)").
- Data profile + precomputed facts are given to the LLM (owner agreed to profile).

## Design conclusions from discussion
- Task = one source x account (x region for inventory). Global pool 6 workers; per-account cap 4 concurrent region tasks (independent limits; per-account semaphore; round-robin queueing for fairness).
- Credentials cached per account for the run (AssumeRole once, refresh if <5 min left). "Session" = boto3 Session, not a worker.
- Throttling: botocore adaptive retries (8 attempts) then status error; ADD final retry pass for throttled tasks.
- Timeouts: per-worker/per-account deadlines (default 10 min, config), unfinished tasks labelled `error: timed out`; stop waiting at cap (threads cannot be killed).
- Execution: collectors are pure functions: collect_payer(management_id, member_ids) and collect_account(account_id) -> write JSON to S3 (per-account prefix). EXECUTION_MODE=threads (v1/test) | microvm (later). microVM-per-account requires an orchestrator: Step Functions Standard + Map (MaxConcurrency) + dispatcher Lambda + waitForTaskToken; worker calls SendTaskSuccess/Failure; Catch converts failure to status. (Built-in SFN AgentCore integration is for harness only: not usable for container runtime.) Cap on microVM concurrency is self-imposed (platform: 2,500 active sessions/acct non-US; 400 new sessions/min/endpoint container).
- With microVM cap 4 and 10 min/account: 20 accounts = 5 waves = ~50 min; for 10 min total you need ~20 parallel.
- Latency: no published numbers; measure each task and log durations; set caps from data. Support API quota 5 ops/s/region; TA API 100/s (DescribeCases not named).
- Costs (assumptions, unit prices verified): Runtime ~$0.015, CI ~$0.005, Nova Micro <$0.01 per run; Cost Explorer $0.01/request => hybrid ~$0.10, per-member ~$1.20-2.00; total ~$0.15 hybrid vs ~$1.3-2.2 per-member. microVM-per-account adds ~$0.15-0.20.
- Reference QBR covered 54 accounts => 20 cap applies to per-account (member-role) collection only; payer data can cover any count.

## Data flow decisions (this turn)
- Raw per source/account kept in S3 under jobs/<id>/raw/<account>/<source>.json (audit; short retention; sensitive).
- Normalise: raw -> canonical tables (one per source, account_id column; Decimal money, UTC months) -> slide-ready (pivot, top-N+Other, formatted strings, series arrays) -> pydantic validate -> status envelope.
- Facts engine: deterministic python functions on canonical tables emit Fact{id,text,value,unit,direction,source}; thresholds; LLM references fact ids; strict mode: numbers in insights come ONLY from fact text; optional qualitative sentence w/o digits; validator checks every number in LLM output against allowlist, else replace with fact text.
- Data profile per section: row_count, pages_needed, truncated_count, series_count, categories_count, max_label_len, has_data.
- Model input per call: system prompt + skill (inline for Nova; AgentSkills plugin for Sonnet/Opus) + section JSON + facts + profile + slide plan + customer/period. Never raw responses, creds, ARNs, other customers' data. Model cannot see rendered slides (no LibreOffice in interpreter).

## To implement in v2 docs/files
1. build_helpers.py: slide_table_paged; facts-aware insights (fact ids); keep content area constants.
2. Skill refs: deck-structure (paged tables), data-contract (+facts, +profile), new references/facts-and-insights.md.
3. CURSOR_INSTRUCTIONS v2: sections for form/modes, collectors split + EXECUTION_MODE, orchestrator (optional, phase 2), retry pass, timeout labelling, facts engine, profile, portfolio schema (management_id + members), customer onboarding (fixed role name, template params agent account ID + ExternalId, StackSets).
4. Open verify list retained (Nova profile id, CI binary IO, error codes, CFN props, TA org view, member CE access).

## Auth, portfolio and tenancy decisions
- Cognito `sub` = tam_id. Created by Cognito at first sign-up, not by our code at runtime. WHY: no ID scheme to maintain; the API Gateway JWT authorizer passes the verified claim to the Lambda, so the client can never choose its own tam_id. (Claim passing for HTTP API to be verified.)
- Portfolio is admin-provisioned, NOT entered by the TAM. WHY: if a TAM could type any account ID, the server-side ExternalId lookup would let them assume a role in a customer they do not serve (confused-deputy). Self-sign-up disabled for the same reason.
- Two tables. `portfolios` (PK tam_id, SK customer_id; management_id, member_account_ids) and `customers` (customer_id; ExternalId reference to SSM/Secrets Manager, never in the item). WHY: ExternalId is one per customer and must stay server-side.
- Test mode: fixed tam_id plus a seed script. WHY: login-free now, Cognito seam kept so nothing is rewritten later.
- Agent identity is the fixed role `aivar-tam-aid-runtime-role`. Customers' read-only role has a fixed name (`AivarTAM-ReadOnly-Review`, configurable via READONLY_ROLE_NAME). WHY: one predictable name lets the app work across customers with no per-customer config; customers' trust policies must point at THIS deployment's runtime role (account ID differs between personal and org deployments).

## Skills and helpers review (this turn)
Finding: the attached skill and helpers reproduce the reference deck but do not generalise to realistic data.
- Stress-test defects found: titles wrap at ~30 chars (not 45); silent row truncation; table overflow; raw chart axes; negative-label placement; repeated series colours; KPI overflow; weak check_deck().
- Decision: apply fixes in COPIES only. Owner's attached originals are never touched. Branding left as is (owner).
- Fix list 1: code-enforced fit (shrink/wrap/truncate with ellipsis, never silently drop rows), paged tables (`slide_table_paged`, "(1 of N)"), chart formatting (number formats, axis units, limited palette, legend rules), KPI tile fit, stronger check_deck() (overflow, title length, font floor, empty placeholders, visual ratio). WHY: models cannot see rendered slides, so quality must be enforced by code, not by prompt.
- Also add: source footers, speaker notes, currency and account names in the data contract, QBR writing guidance with examples, `slide_count()` documented in the rules file.
- Model review loop (render + vision) EXCLUDED for now. WHY: owner asked; adds cost and latency (render step plus image tokens for ~25 slides). Replaced by deterministic checks in helpers. A render-to-image step for human eyes only can be added later at no token cost.

## Visuals decisions (this turn)
- Native python-pptx first (editable, theme-matched): charts (bar, line, pie, doughnut, area, scatter, radar, bubble) and shapes (heatmap via table fills, gauge via doughnut, progress bars, rating chips, timeline, simple diagrams).
- Matplotlib PNG: owner said do not fret. Treat as optional fallback, not a dependency (presence in Code Interpreter unverified). WHY: PNG is not editable, fixed resolution, off-theme.
- Known limits: no SVG insertion, no native waterfall/treemap/sunburst, combo charts need XML hacks, AWS architecture icons need licensed assets.
- Owner: not every row of data needs a visual. Visuals must be chosen with judgment.
- Decision: `choose_form(profile)` in code returns chart|table|kpi|text from the data profile (row_count, series_count, categories_count, has_data). Model may request a form but cannot override. WHY: left free, the model charts everything.
- Rules: <3 points => KPI + sentence; doughnut/pie <=5 slices (rest as Other); bar top 5-8; heatmap for source x account grids; gauge only for 1-2 headline coverage figures; timeline only for several dates; tables for lookup and action lists; rating chips carry a text label (never colour alone).
- Every visual has one takeaway; slide title states the finding. Max 1-2 visuals per slide; target ~40-50% visual slides, reported by check_deck(). Long raw tables (inventory, full recommendations, recent cases) go to an appendix. Thin or insufficient data => text or insufficient slide, never a chart from one point.
- Skill gets a "when NOT to chart" section (reasoning for the model, since code cannot judge usefulness).

## Pending (resolved 2026-11-27 12:07)
- Fix list 1 + choose_form + native recipes: APPROVED implicitly by the instruction to write v2 from this log. They are specified in v2 and applied to the copies under out/aivar-tam-agentic-aid/.
- Management filled / members empty: CLOSED. Run is rejected (see Input modes).
- v2 CURSOR_INSTRUCTIONS: STARTED on owner's instruction.

## UI decisions (owner, 2026-11-27)
- Retain the current aesthetics (light airy Fatalis look, Inter, measured tokens). No restyle.
- The management account field must be visibly OPTIONAL: label "Management account (optional)", helper text explaining what it buys, and an empty-state that does not look like an error. WHY: with two modes, a blank field is a legitimate choice (Mode 2), and an unmarked field reads as required.

## Input modes and validation (owner decision, 2026-11-27)
- microVM concurrency cap = 20 (config MICROVM_CAP=20). WHY: owner choice; = MAX_ACCOUNTS so all accounts run in one wave (~10 min total instead of ~50 min at cap 4). CONSEQUENCE: orchestrator (Step Functions Standard + Map + dispatcher Lambda + waitForTaskToken) is no longer optional phase 2 for microvm mode; threads mode stays as the v1/test fallback.
- Exactly two modes (supersedes the earlier "management + empty members" open question, which is closed):
  1. Management + member IDs: management role used for payer-scoped data (CE, SP/RI, COH), filtered per member; per-account calls per member (one microVM each) plus one payer microVM.
  2. Member IDs only: assume the read-only role in each member account; per-member CE.
- Management ID alone => run is REJECTED (HTTP 400, message: add at least one member or clear the field). WHY: nothing to review; auto-discovery removed to avoid unrequested scope.
- Management-field validation, layered (cheap to expensive):
  a. Format 12 digits, no duplicates.
  b. Portfolio: management field only offers/accepts accounts whose portfolio record has management_id; a member ID cannot be chosen by design.
  c. Live check (defence in depth): after AssumeRole, sts:GetCallerIdentity confirms the account; organizations:DescribeOrganization (callable from ANY account in an org; returns MasterAccountId) compared with the entered ID. Equal => ok. Different => reject with "X is a member account; its management account is Y" and offer a one-click fix only if Y is in the portfolio (never silent swap). AWSOrganizationsNotInUseException => standalone account: reject mode 1, suggest mode 2.
  d. Members belong to that org: organizations:ListAccounts (management account only) must contain every member and be ACTIVE; list offenders.
- Read-only role must therefore allow organizations:DescribeOrganization and ListAccounts (management account role). Show IDs and portfolio customer names only; never MasterAccountEmail (PII).
- TEST IMPLICATION: owner's personal account is standalone, so mode 1 cannot be live-tested there; only mode 2 can. Mode 1 gets unit tests with mocked Organizations responses.

## Mode 1 microVM layout (owner decision, 2026-11-27)
- Mode 1 = 1 payer microVM (CE, SP/RI, COH; filtered by account ID) + 1 microVM per member (inventory, IAM, Support, per-account TA). Up to 21 sessions; MICROVM_CAP=20 applies to per-member microVMs; payer microVM runs alongside.
- WHY: management role cannot read inside member accounts; the only workaround (OrganizationAccountAccessRole) is admin-level and breaks the read-only principle. Single-microVM options rejected: payer-only gives a thin deck; threads-in-one-microVM is slower.
- Mode 1 therefore still needs the read-only role in every member account (same as Mode 2); the management role adds payer-scoped data and saves ~6-10 paid CE requests per member.

## v2 written and stress-tested (2026-11-27)
- docs/CURSOR_INSTRUCTIONS_V2.md written (23 sections, ~11k words). v1 retained for history, marked superseded.
- Helpers upgraded in the copy: fit enforcement (shrink -> wrap -> ellipsis), slide_table_paged, choose_form, heatmap/gauge/progress/rating chip/timeline/doughnut, source footers, speaker notes, slide_count, stronger check_deck (issues vs warnings, visual ratio).
- New reference files: visual-selection.md, facts-and-insights.md. Updated: SKILL.md, python-pptx-rules.md, deck-structure.md (appendix), design-tokens.md.
- Stress test v2 (47-row table, 9 series, 106-char title, hostile labels): issues = [] ; 47 of 47 rows kept across 6 pages; visual ratio 0.65.
- Defects found and fixed during the stress test: timeline end labels ran off-slide; heatmap row labels measured against the wrong column width; heatmap legend landed on the last row (moved above the grid); gauge printed its series name as a title; table capacity computed from the requested row height (0.34in) instead of the rendered one (~0.42in), so the last row sat on the footer; CONTENT_RIGHT 12.6 -> 12.4 to clear the decorative bar; truncation log collapsed to one counter.

## Phase 1 API contracts and pagination (2026-12-04)
- Baseline branch: `tam-demo-1` (from `tam-member-mode`); work on `feat/phase-1`. Deploy region/stack deferred; AI gateway URL/key are placeholders in settings (`AI_GATEWAY_*`).
- Added `collectors/contracts.py` + `tests/test_api_contracts.py` so request/response/token names are asserted against botocore models. Collectors import field names from the registry (fixes D1 SP keys: `SavingsPlansCoverages` / `NextToken`, `SavingsPlansUtilizationsByTime`).
- Added `aws_calls.paginate` + `make_client` (adaptive retries, max_attempts=8) and `regions.enabled_regions` (full sorted scan; `PER_ACCOUNT_REGION_CAP` is concurrency only).
- Removed silent `[:12]` from collectors; Support `includeCommunications=False` + `account_id`; COH keeps account/region/resource fields and dedupes; TA fallback marks `definitions_only`; IAM report uses exponential backoff up to `IAM_REPORT_DEADLINE_SECONDS` and parses all users.
- New settings: `COLLECT_MAX_PAGES` (default 100), `IAM_REPORT_DEADLINE_SECONDS` (60), `AI_GATEWAY_BASE_URL` / `AI_GATEWAY_API_KEY` placeholders.

## Phase 2 canonical collation and facts (2026-12-04)
- Multi-account merge is canonical-first (`normalise/collation.py`): additive metrics sum by month; inventory/support/security/TA concatenate; Mode 1 ownership is data-driven (`MODE1_PAYER_SOURCES` / `MODE1_MEMBER_SOURCES`).
- Ratio metrics (SP/RI %): never averaged. Mode 2 multi-account keeps `per_account_series` and emits fact `commitments.not_aggregated`.
- Section status: `ok` if any account contributed; `per_account_status` always carried when present; presentation truncation recorded as `profile.truncated_count` via `_presentation_truncated`.
- Facts engine extended for all seven sources + coverage; `validate_insight_numbers` accepts data-label digits and is used by `guard_insight_list` on the fallback snippet path.
- `build_slide_data_v2` builds canonical tables (no longer discarded); orchestrator uses it.

## Phase 3 concurrency and progress (2026-12-04)
- Scheduler (`execution/scheduler.py`): global, per-account, and per-service semaphores; round-robin fairness; deadline → `timed_out`; one throttled retry pass; structured task logs.
- Collect units run the seven sources concurrently (wall time ≈ max). Unit status is `ok` / `partial` / `failed` from source statuses (D12/D13).
- Settings: `COLLECT_GLOBAL_WORKERS`, `COLLECT_PER_ACCOUNT_CONCURRENCY`, CE/Support service caps, `ACCOUNTS_PER_MICROVM`, `MAX_ACCOUNTS_PER_JOB` (default 60; `MAX_ACCOUNTS` deprecated alias), SFN timeout/attempts for poll deadline.
- MicroVM poll writes a heartbeat every cycle; deadline = waves × timeout × attempts + margin.
- Progress: `account_done` ADD `accounts_done` + `account_status` map; collect steps warn/fail from real unit outcomes.
- `deploy/bench_collect.py --dry-run` for CI; live mode gated by `--i-confirm-live`.

## Phase 4 cross-account references (2026-12-04)
- Package `agent/pipeline/xref/`: pure extractors (ARN / policy / named fields only — never bare 12-digit free-text), `XRef` + `EvidencePtr`, classification ladder (`self` → `in_scope` → `same_org_out_of_scope` → `external_org` → `aws_owned` → `unknown`).
- `config/aws_owned_accounts.json` ships empty (`# TODO(input-needed)`); do not invent AWS-owned IDs.
- Collectors: network describes (peering, TGW attachments, SG UserId pairs, VPC endpoints) + RAM (`OTHER-ACCOUNTS`) + Organizations `ListAccounts` (when usable). Inventory harvests ARN account segments with zero extra calls and folds them into `cross_account` after concurrent collection.
- New source key `cross_account` (SOURCE_KEYS now 8). Canonical table `cross_account.refs`; slide section groups by destination+kind; facts summarise outside-selection links.
- `XREF_POLICY_SAMPLE_CAP` default 0 (per-resource policy sampling off).
- ASSUMPTION: ARN partitions `aws-us-gov` / `aws-cn` parse but production labelling is commercial `aws` only.
- ASSUMPTION: RAM control-plane client uses the session home region.
- **IAM (approved for templates 2026-12-04):** added explicit actions on `infra/05-readonly.yaml` and `infra/20-customer-readonly.yaml`: `ec2:DescribeVpcPeeringConnections`, `DescribeTransitGatewayAttachments`, `DescribeSecurityGroups`, `DescribeVpcEndpoints`, `DescribeNatGateways`, `DescribeAddresses`, `elasticloadbalancing:DescribeLoadBalancers`, `ram:GetResourceShares`, `ram:ListPrincipals`. No wildcards. Blast radius: every customer account that trusts `AivarTAM-ReadOnly-Review` gains read of peering/TGW/SG/VPCE/NAT/EIP/ELB/RAM metadata across Regions the role can reach; no write/mutate; NAT/EIP/ELB are for QBR Tier B network slides and are unused by the Phase 4 collector today. **Live stack/customer redeploy still waits on the owner's deploy run** (not applied from the agent).

## Phase 5 report types SBR and QBR (2026-12-04)
- Registry `agent/pipeline/reports.py`: `sbr` (default) and `qbr`. API `POST /jobs` accepts `report_type`; invalid → `invalid_report_type`. Job row + runtime payload carry it; S3 key `jobs/<id>/<SBR|QBR>_<customer>_<period>.pptx`.
- `git mv skills/qbr-deck-builder → skills/sbr-deck-builder` (it always built the SBR). Shared refs/helpers under `skills/_shared/`. New `skills/qbr-deck-builder/` for the real QBR; Sample QBR.html copied into `assets/reference/` (source snapshot left in `aivar-tam-agentic-aid-1/`).
- # ASSUMPTION: QBR reuses `sbr-deck-builder/assets/template.pptx` master until a dedicated QBR template is supplied (open question 1).
- QBR v1 plan = Tier A+B only; Tier C (Marketplace/GenAI/Partner-Led Support/funding narrative/DIY playbook/network diagram) deferred. Golden test pins SBR `build_plan` section order/titles unchanged.
- Skill script paths keep thin shims to `_shared/scripts/build_helpers.py` so public helper names stay stable.

## Phase 6 central LLM gateway + DeckSpec (2026-12-04)
- All model I/O lives in `agent/llm/`. Boundary test `tests/test_llm_boundary.py` forbids gateway/provider call sites elsewhere. Deprecated shims: `agent/pipeline/build/model_client.py`, `agent/pipeline/build/prompts.py` (re-export only; remove after one release).
- Settings: `LLM_GATEWAY_*`, `LLM_MODEL_AUTHOR/LIGHT`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_ATTEMPTS`, `LLM_DIGEST_MAX_CHARS`, `LLM_PROMPT_VERSION`, `DECK_AUTHORING_MODE=spec|snippets` (default **snippets** until live comparison). `LITELLM_*` / `AI_GATEWAY_*` / `MODEL_*` remain aliases for one release. Model aliases are PLACEHOLDER + `# TODO(input-needed)`.
- Spec path: model returns DeckSpec JSON → validate → one repair (Haiku then Sonnet) → deterministic `fallback_spec_for`. Renderer `skills/_shared/scripts/render_spec.py` runs identically local and in Code Interpreter. Snippet path kept, routed through `generate_fenced_python` in `agent/llm`.
- Account IDs aliased to A01… in digests; renderer (not model) owns real IDs in tables.
- Offline compare: `scripts/compare_authoring_modes.py`.
- **Infra (propose only — STOP):** once `MODEL_PROVIDER=gateway` is the only production path, remove runtime role `Sid: BedrockModel` (`bedrock:InvokeModel|InvokeModelWithResponseStream|Converse|ConverseStream`) from `infra/10-app.yaml`. Keep Code Interpreter actions. Do not apply until owner approves.

## Phase 7 registry backend (2026-12-04)
- Standing DynamoDB `registry` table (`pk`/`sk`): `ORG#…/META`, `ORG#…/ACCT#…`, reverse `ACCT#…/ORG`, `REGISTRY/VERSION` (ADD bump).
- `GET /api/registry` with ETag / If-None-Match → 304. `GET /api/portfolio` is a deprecated alias of the registry shape.
- `POST /api/jobs` accepts `requested_by` (≤60, sanitised) and `use_management`; mode rules: Mode 1 only when opted in + single org + `management_status=verified`; else Mode 2 with `mode_reason` in `{user_opted_out, spans_organisations, management_unverified}`.
- Orchestrator calls `validate_management_account` before collect when Mode 1 (D16).
- `CROSS_ACCOUNT_MODE=off|external_id` (default off). ExternalId from SSM by parameter name only.
- Seed: `deploy/seed_registry.py` (+ `.sh`) dry-run by default; `--yes` to write.
- D14: portfolios AccessDenied no longer swallowed; API role gains `dynamodb:Query` on portfolios and GetItem/Query/Scan on registry.
- **IAM propose only (STOP):** runtime `ssm:GetParameter` on `EXTERNAL_ID_PARAM_PREFIX/*` and broader `sts:AssumeRole` for customer accounts — UNVERIFIED whether org-condition scoping is possible. Do not enable `CROSS_ACCOUNT_MODE=external_id` in shared envs until approved.

## Phase 8 frontend (2026-12-04)
- White + navy AppShell (rail + navy header); New Review uses organisation cards, search/filter, sticky SBR|QBR bar, management switch when it qualifies, count guard from `/health.max_accounts`.
- Added pinned deps: `@tanstack/react-virtual@3.13.12`, `vitest@3.2.4`, Testing Library + jsdom (needed for Phase 8 acceptance; owner asked to finish remaining tasks).
- Live Run: ring KPI tiles, activity table, per-account progress. Results: report-type chip, scope note, source doughnut, navy download, past-runs table.
- Gateway URL/key still placeholders (`# TODO(input-needed)`).

## Phase 9 deploy / docs / final sweep (2026-12-04)
- **Template (not live-applied):** `infra/10-app.yaml` now wires `COLLECT_*` and `LLM_*` / `DECK_AUTHORING_MODE` / `MAX_ACCOUNTS_PER_JOB` onto AgentRuntime (+ API subset), parameterises SFN `TimeoutSeconds` / `MaxAttempts` from `CollectSfnTaskTimeoutSeconds` (900) and `CollectSfnTaskAttempts` (3). Registry table + API Query already landed in Phase 7.
- **`deploy/deploy.sh`:** passes the new CloudFormation parameters from env (placeholders for gateway URL/models until supplied).
- **`deploy/deploy_phase6.sh`:** left alone — stale, hardcodes Nova `ModelId`, skips dispatcher zip / frontend build / new params. **Owner decision needed:** delete, fold into `deploy.sh`, or keep as a narrow legacy path.
- **Bedrock invoke removal:** still propose-only — see `docs/proposals/phase9-bedrock-removal.md`. `Sid: BedrockModel` remains until gateway is sole production path.
- **`.cursor/rules/qbr.mdc`:** globs still point at nonexistent `src/qbr/**`. Proposed correction in `docs/proposals/phase9-qbr-mdc.md` — **ask before editing** the rule file.
- **CFN tags (flag only, unchanged):** every resource uses `Owner=!Ref OwnerTag` (deploy hardcodes `OwnerTag=Sukesh`), `Project=aivar-tam-aid`, `Environment=test`, `Managed-By=cloudformation`. Against Aivar tag policy: `Owner` should be `<name>@aivar.tech`, `Environment` must be `dev|stage|prod` (not `test`), `Managed-By` should be `terraform` for Terraform-managed resources (these stacks are CloudFormation today). `Name` is missing on many covered resources. Do not change in this phase — platform/owner review.
- **Authoring mode:** default remains `snippets`; flip to `spec` only after owner reviews `scripts/compare_authoring_modes.py` numbers (open question 5).
- **Management mode:** Mode 1 only when `use_management` + single org + `management_status=verified`; else Mode 2 with `mode_reason` (Phase 7).
- **Account aliasing:** digests use A01…; renderer owns real account IDs (Phase 6).
- **Concurrency / benchmark plan:** thread defaults `COLLECT_GLOBAL_WORKERS=6`, per-account 4, CE/Support 2; `MAX_ACCOUNTS_PER_JOB=60` (SKELETON). Benchmark with `scripts` / Phase 3 harness against a representative customer size before locking caps (open question 2).
- **Forbidden-word test:** `tests/test_forbidden_word.py` scans agent/backend/config/deploy/docs/frontend/src/scripts/skills/tests.
- Gateway URL/key still placeholders (`# TODO(input-needed)`).

### Verified defects (D1–D16) and fixes (summary)
| ID | Issue | Fix phase |
|----|-------|-----------|
| D1–D11 | API shape / pagination / region / collector correctness | 1 |
| D12–D13 | Unit status ok/partial/failed from source statuses | 3 |
| D14 | Portfolios AccessDenied swallowed | 7 |
| D15 | Progress / heartbeat honesty under SFN poll | 3 |
| D16 | Mode 1 without management identity validation | 7 |

### Open questions (still owner)
1. QBR template: reuse SBR `template.pptx` master, or client-supplied QBR template?
2. Is the 54-account reference customer the sizing target for `MAX_ACCOUNTS_PER_JOB`, or plan higher?
3. Real gateway aliases for Sonnet 5.5 / Haiku 5.5, and does the gateway support `response_format` JSON mode?
4. Who owns the AWS-owned account-ID allowlist (`config/aws_owned_accounts.json`)?
5. Adopt `DECK_AUTHORING_MODE=spec` as default after comparison, or keep snippets primary?

## Post-phase-9 audit fixes (branch fix/post-phase-9)
Audit of feat/phase-9 found wiring gaps and bugs; fixed test-first. Decisions worth keeping:
- **Collation:** merging stamps each part with its `_account_id` (positions were unreliable once failed members were filtered, which mislabelled commitments). Months are always merged chronologically (order independence). A member with no output becomes an explicit per-account `error`; `merge.py` logs and records `load_error` instead of swallowing.
- **Canonical tables now drive list-based facts** (inventory, security, support, Trusted Advisor, cross-account, optimization counts/totals). Section builders still produce presentation tables. Optimization count is no longer capped by the 12 presentation rows. Unknown root MFA/key status is its own fact (`security.root_status_unknown`), not "MFA off".
- **IAM report timeout** is flagged (`report_pending_accounts`); Trusted Advisor falls back to Support definitions only for not-usable errors (never for throttling/5xx).
- **Scheduler:** deadline no longer joins hung threads (`shutdown(wait=False, cancel_futures=True)`); one process-wide global semaphore is shared by every per-account scheduler call (threads mode previously allowed workers × accounts); `guarded()` records throttles so the one retry pass actually fires; per-task calls/pages/throttles are real (contextvar `CallStats`, propagated into helper pools via `submit_with_context`). `threads.run_tasks` honours the collect deadline. A timed-out source is still `status=error` (schema statuses are fixed) with `timed_out: true`.
- **Progress:** workers report `account_done` live from `run_task_unit` (members only). The write is atomic and idempotent (`SET account_status.#a ... ADD accounts_done` guarded by `attribute_not_exists`) and no longer overwrites other workers' map. Job rows start with `accounts_total/accounts_done/account_status`; the API serialises DynamoDB numbers as JSON numbers.
- **Task context travels with the task:** `Task` carries the full selection (in-scope labelling), org account ids (one `ListAccounts` per job via the Mode 1 identity check; `None` = unknown), external-id param and requester, through Step Functions/dispatcher/worker. Evidence pointers use the real job id. `clear_cache(account_id)` is per account and the session cache is locked.
- **Not done on purpose:** `StopRuntimeSession` (a session stopping itself mid-request is unsafe; instead `RuntimeIdleTimeoutSeconds`, default 300, reclaims idle sessions and open async tasks keep busy sessions alive); the dispatcher uses bounded backoff on throttling rather than a bucket (Map `MaxConcurrency` already bounds simultaneous starts); `bench_collect.py --live` is still unimplemented; Region/xref helper threads are bounded per account but do not take the global semaphore; region hints are unused (Regions are all scanned; hints could only reorder).
- **Gateway client:** read-body timeouts and connection resets are retried; DNS/TLS failures are not; `Retry-After` is capped at 30s and accepts HTTP-dates; no sleep after the last attempt.
- **Spec path:** the validator checks titles (numbers, banned term, ARN, account ids/aliases, placeholders), footers, plan coverage (exactly the planned slides, reordered to plan), catalogue types/visuals, fact citations restricted to the slide's own sources, `data_ref` roots, and non-ok sections by catalogue sources (not the slide id). Error text now names the invented numbers. The repair prompt includes the previous JSON. Aliases (A01…) are restored to real ids in bullets/footers after validation; titles may not contain them. The digest converts 12-digit numeric values instead of crashing and a digest failure falls back to the deterministic spec. The spec path result now includes `insufficient_sections` (it was missing and would have failed at publish).
- **Renderer:** substitutes `{{fact:id}}` (unknown ids never print literal braces), builds the agenda from the spec, KPIs from facts, insufficient slides from the section's own reason, default `data_ref` from the title, and renders in a scratch directory (no stray `template.pptx`). A table view that was not collected becomes an insufficient slide instead of an empty table. The deterministic fallback spec cites real facts.
- **Prompt:** snapshot digests pinned in `tests/test_llm_fixes.py`; `LLM_PROMPT_VERSION` bumped to 2026-12-05.1.
- **QBR Tier B:** the inventory collector now emits posture records (EC2 architecture/IMDS/public IP/AZ, RDS Multi-AZ/version/backup/encryption/public, Aurora members, EKS version/endpoint/logging/support type, ElastiCache engine/AZ) from the SAME describe responses, plus NAT gateways, idle Elastic IPs, internet-facing load balancers and world-open admin/database security groups (3 small describes per Region; roles that predate these actions are skipped and the deck says network data was not collected). Contracts for all fields are checked against botocore. Facts and per-account tables feed the QBR "EC2 posture / RDS and Aurora / ElastiCache / EKS clusters / Network findings" slides. Catalogue entries now carry `id`, `section`, per-slide `allowed_visuals`, `min_status`, `appendix_of`. Tier C items remain unbuilt.
- **Registry:** `GET /registry` answers `If-None-Match` (strong, weak, lists, `*`) from the single version item without scanning; job polling and downloads no longer load the registry/portfolio; `put_org`/`put_account` are single DynamoDB transactions; the seed CLI validates the whole file first (digits, duplicates, cross-org conflicts, statuses), reports removals as not applied, and requires `--allow-verified` to write `verified`. The registry table is `Retain` + point-in-time recovery (teardown no longer deletes it; delete it deliberately).
- **Frontend:** registry polling honours 304 and keeps data; 403 `registry_access_denied` is surfaced (legacy `/portfolio` only on 404); "New" pill, toast, `management_is_member` banner, filters, organisation cards, dynamic virtualisation, 8-source progress, per-account progress, component tests (116 frontend tests).
- Still open (owner): everything listed under "Open questions (still owner)" above, plus approval of the IAM wiring for `CROSS_ACCOUNT_MODE=external_id` and removal of `BedrockModel`.

## Member deploy readiness (gateway-only, honest progress)

- **Gateway only:** removed the Bedrock path (`_bedrock_fenced`, `MODEL_ID/REGION/PROVIDER`, `LITELLM_*`, the `model_client` shim, the preflight Converse smoke) and the `BedrockModel`/LiteLLM IAM statements and stack parameters. `tests/test_llm_boundary.py` and `tests/test_app_stack_phase9.py` now fail if any of it returns. `docs/proposals/phase9-bedrock-removal.md` is applied.
- **ExternalId switch:** `CrossAccountMode` (off | external_id), `ReadonlyRoleName`, `ExternalIdParamPrefix` stack parameters; `ssm:GetParameter` and the cross-account `sts:AssumeRole` resource are granted only when the switch is on. `20-customer-readonly.yaml` takes an optional `ExternalId` (empty = no condition).
- **Review role trims:** dropped `support:DescribeSeverityLevels` and `sts:GetCallerIdentity` (never called / always allowed).
- **LLM bounds:** 60 s timeout, 3 attempts, `LLM_BUILD_BUDGET_SECONDS=300`, breaker after two failed sections; a CloudFormation Rule refuses placeholder gateway values when `DeckPreferFallback=0`.
- **Mode 1 saving:** member tasks no longer repeat the payer-scoped billed calls (cost, commitments, optimization) when a payer task covers them.
- **Honest progress:** jobs now carry `source_totals` and `source_progress` (idempotent per source and unit); the UI bar is `len(progress) / total`.
- **Left for the owner:** `deploy/deploy_phase6.sh` is stale (hard-coded Nova, old parameters) and should be deleted; API access control is parked (the API is open to anyone with the URL).

## Collection follows the report type; API package fix

- **Report-driven collection:** `config/report_catalog.py` is the single catalogue of sources and per-report source lists. The SBR deck has no network or cross-account slides, so the SBR collects seven sources (no `cross_account`); the QBR collects all eight. The list drives member task `skip_sources`, merge, normalisation (coverage rows, executive `sources_total`, coverage facts), `insufficient_sections`, the model digest (`meta.excluded_sources`), job progress totals and the UI bars (`sources_excluded`).
- **Fixed on the way:** the executive KPI hard-coded `sources_total = 7` while coverage facts used 8; both now use the report's real source count.
- **Packaging bug fixed:** `backend/api/validate.py` and `handler.py` imported `agent.pipeline.reports`, but the API/dispatcher zip contains only `backend/` and `config/`, so the deployed API would have failed at import. The shared pieces now live in `config/`, and `tests/test_report_sources.py` imports the handler from a backend+config-only copy.
