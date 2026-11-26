export type JobStatus =
  | 'queued'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'stalled'

export type StepState = 'pending' | 'running' | 'done' | 'warn' | 'failed'

export type SourceStatus = 'ok' | 'insufficient' | 'denied' | 'error' | 'partial'

export interface HealthResponse {
  ok: boolean
  model_id: string
  region: string
}

export interface PortfolioResponse {
  tam_id: string
  account_ids: string[]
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
}

export interface CreateJobBody {
  account_ids: string[]
  period: { start: string; end: string }
  customer_name: string
}

export const SOURCE_LABELS: Record<string, string> = {
  cost: 'Cost Explorer',
  commitments: 'Commitments',
  optimization: 'Cost Optimization Hub',
  trusted_advisor: 'Trusted Advisor',
  support: 'Support cases',
  inventory: 'Inventory',
  security: 'Security posture',
}

export const SOURCE_ORDER = [
  'cost',
  'commitments',
  'optimization',
  'trusted_advisor',
  'support',
  'inventory',
  'security',
] as const

export const DEFAULT_STEPS: JobStep[] = [
  { key: 'assume_roles', label: 'Verifying access to your accounts', state: 'pending' },
  { key: 'collect_cost', label: 'Collecting cost and commitments', state: 'pending' },
  { key: 'collect_opt_ta', label: 'Collecting optimization and Trusted Advisor', state: 'pending' },
  { key: 'collect_support', label: 'Collecting support cases', state: 'pending' },
  { key: 'collect_inv_sec', label: 'Collecting inventory and security posture', state: 'pending' },
  { key: 'normalise', label: 'Normalising data', state: 'pending' },
  { key: 'build', label: 'Writing the deck', state: 'pending' },
  { key: 'publish', label: 'Publishing your file', state: 'pending' },
]
