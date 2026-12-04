import type { RegistryResponse } from '../lib/registryTypes'

export type { RegistryResponse }
export type {
  ManagementStatus,
  ModeReason,
  RegistryAccount,
  RegistryOrganisation,
} from '../lib/registryTypes'

export type JobStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'stalled'

export type StepState = 'pending' | 'running' | 'done' | 'warn' | 'failed'

export type SourceStatus = 'ok' | 'insufficient' | 'denied' | 'error' | 'partial'

/** Outcome of one unit (e.g. one member account) of one source. */
export type UnitStatus = 'ok' | 'partial' | 'insufficient' | 'denied' | 'error'

export type ReportType = 'sbr' | 'qbr'

export type AccountRunStatus =
  | 'queued'
  | 'running'
  | 'ok'
  | 'partial'
  | 'failed'
  | 'timed_out'

export interface HealthResponse {
  ok: boolean
  status?: string
  model_id: string
  model_provider?: string
  region: string
  execution_mode?: string
  max_accounts?: number
}

export interface CustomerRef {
  customer_id: string
  customer_name: string
  management_id: string | null
  member_account_ids: string[]
}

export interface PortfolioResponse {
  tam_id: string
  customers: CustomerRef[]
  /** Legacy flat list kept during transition. */
  account_ids?: string[]
  deprecated?: boolean
}

export interface JobStep {
  key: string
  label: string
  state: StepState
  detail?: string
}

export interface JobEvent {
  t: string
  level: string
  msg: string
}

export interface SourceInfo {
  status: SourceStatus | string
  reason?: string
  per_account?: Record<string, string>
}

export interface JobResult {
  s3_key?: string
  slide_count?: number | string
  build_mode?: string
  insufficient_sections?: string[]
  sources_ok?: number | string
  sources_total?: number | string
}

export interface Job {
  job_id: string
  tam_id?: string
  customer_name?: string
  account_ids?: string[]
  period?: { start: string; end: string }
  status: JobStatus | string
  stage?: string
  percent?: number | string
  heartbeat_at?: string
  created_at?: string
  steps?: JobStep[]
  events?: JobEvent[]
  sources?: Record<string, SourceInfo>
  result?: JobResult
  error?: string
  report_type?: ReportType | string
  requested_by?: string
  mode?: number | string
  mode_reason?: string
  management_id?: string
  /** Integer count (numbers may arrive as strings). Legacy jobs sent an id map. */
  accounts_done?: number | string | Record<string, string>
  accounts_total?: number | string
  /** Per-account state keyed by account id. */
  account_status?: Record<string, AccountRunStatus | string>
  /** Units each source needs (member accounts, or 1 for payer-scoped sources). */
  source_totals?: Record<string, number>
  /** Sources this report does not collect (no bar is shown for them). */
  sources_excluded?: string[]
  /** Finished units per source, keyed by unit (e.g. account id) with their outcome. */
  source_progress?: Record<string, Record<string, UnitStatus | string>>
}

export interface CreateJobBody {
  customer_id?: string
  management_id?: string | null
  member_account_ids?: string[]
  /** Legacy flat list when selection spans organisations. */
  account_ids?: string[]
  period: { start: string; end: string }
  customer_name: string
  report_type?: ReportType
  requested_by?: string
  use_management?: boolean
}

export class ApiError extends Error {
  status: number
  code?: string
  offending_ids: string[]

  constructor(
    message: string,
    opts: { status: number; code?: string; offending_ids?: string[] },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = opts.status
    this.code = opts.code
    this.offending_ids = opts.offending_ids || []
  }
}

export const SOURCE_LABELS: Record<string, string> = {
  cost: 'Cost Explorer',
  commitments: 'Commitments',
  optimization: 'Cost Optimization Hub',
  trusted_advisor: 'Trusted Advisor',
  support: 'Support cases',
  inventory: 'Inventory',
  security: 'Security posture',
  cross_account: 'Cross-account refs',
}

/** Payer-scoped in Mode 1; greyed in the form when management is empty. */
export const PAYER_SOURCES = new Set(['cost', 'commitments', 'optimization'])

/** Shared source ordering and denominator: all eight source keys. */
export const SOURCE_ORDER = [
  'cost',
  'commitments',
  'optimization',
  'trusted_advisor',
  'support',
  'inventory',
  'security',
  'cross_account',
] as const

export const DEFAULT_STEPS: JobStep[] = [
  { key: 'assume_roles', label: 'Checking access and account setup', state: 'pending' },
  { key: 'collect_cost', label: 'Collecting cost and commitments', state: 'pending' },
  { key: 'collect_opt_ta', label: 'Collecting optimization and Trusted Advisor', state: 'pending' },
  { key: 'collect_support', label: 'Collecting support cases', state: 'pending' },
  { key: 'collect_inv_sec', label: 'Collecting inventory and security posture', state: 'pending' },
  { key: 'normalise', label: 'Normalising data and computing facts', state: 'pending' },
  { key: 'build', label: 'Writing the deck', state: 'pending' },
  { key: 'publish', label: 'Publishing your file', state: 'pending' },
]
