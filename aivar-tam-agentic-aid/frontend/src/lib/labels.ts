import { DEFAULT_STEPS } from '../api/types'

const STAGE_LABELS: Record<string, string> = Object.fromEntries(
  DEFAULT_STEPS.map((s) => [s.key, s.label]),
)

STAGE_LABELS.done = 'Complete'
STAGE_LABELS.queued = 'Queued'

const STATUS_WORDS: Record<string, string> = {
  ok: 'collected',
  insufficient: 'limited data',
  denied: 'access denied',
  error: 'unavailable',
  partial: 'partial',
  pending: 'waiting',
  running: 'in progress',
  done: 'finished',
  warn: 'limited',
  failed: 'failed',
  succeeded: 'succeeded',
  stalled: 'stalled',
  queued: 'queued',
}

/** Friendly stage title for KPI (short). */
export function friendlyStageTitle(stage: string | undefined): string {
  if (!stage) return 'Starting'
  if (stage === 'done') return 'Complete'
  const full = STAGE_LABELS[stage]
  if (full) {
    // Shorten for the large KPI: first meaningful phrase
    if (stage.startsWith('collect_')) return 'Collecting'
    if (stage === 'assume_roles') return 'Checking'
    if (stage === 'normalise') return 'Preparing'
    if (stage === 'build') return 'Writing'
    if (stage === 'publish') return 'Publishing'
    return full.split(' ').slice(0, 2).join(' ')
  }
  return stage.replace(/_/g, ' ')
}

export function friendlyStageDetail(
  stage: string | undefined,
  steps: { key: string; label: string; state: string }[],
): string {
  if (!stage || stage === 'done') return 'All steps finished'
  const running = steps.find((s) => s.state === 'running')
  if (running?.label) return running.label
  return STAGE_LABELS[stage] || stage.replace(/_/g, ' ')
}

/** Soften collector status lines like cost=ok commitments=insufficient. */
export function friendlyStepDetail(detail: string | undefined, state: string): string {
  if (!detail || !detail.trim()) {
    if (state === 'pending') return 'Waiting…'
    if (state === 'running') return 'In progress…'
    if (state === 'done') return 'Finished'
    if (state === 'warn') return 'Completed with limited data'
    if (state === 'failed') return 'Could not complete'
    return ''
  }
  if (detail.includes('=')) {
    const parts = detail.split(/\s+/).map((token) => {
      const [k, v] = token.split('=')
      if (!v) return token
      const name = k.replace(/_/g, ' ')
      const status = STATUS_WORDS[v] || v.replace(/_/g, ' ')
      return `${name}: ${status}`
    })
    return parts.join(' · ')
  }
  // Hide raw S3 keys / file paths from users
  if (detail.includes('jobs/') || detail.endsWith('.pptx')) {
    return state === 'done' ? 'File ready' : 'Saving file…'
  }
  if (detail.startsWith('slides=')) {
    const m = detail.match(/slides=(\d+)/)
    const mode = detail.includes('mode=fallback')
      ? 'using backup builder'
      : detail.includes('mode=mixed')
        ? 'mixed build'
        : 'model build'
    return m ? `${m[1]} slides · ${mode}` : detail
  }
  if (/^\d+\s+account/.test(detail)) return detail
  return detail
}

export function friendlyEventMessage(msg: string): string {
  const lower = msg.toLowerCase()
  if (lower.includes('review started')) return 'Review started'
  if (lower.includes('review completed')) return 'Review completed'
  if (lower.includes('pipeline failed')) return 'Something went wrong — please retry'
  if (lower.includes('cost explorer calls')) {
    const n = msg.match(/\d+/)
    return n ? `Checked Cost Explorer (${n[0]} calls)` : 'Checked Cost Explorer'
  }
  if (lower.includes('code interpreter')) return 'Building slides'
  // Drop snake_case / dotted identifiers
  if (/[a-z]+_[a-z]+/.test(msg) && !msg.includes(' ')) {
    return msg.replace(/_/g, ' ')
  }
  return msg
}

export type ChipTone = 'green' | 'red' | 'amber' | 'blue' | 'grey' | 'muted'

/** Registry management/account verification status as a labelled chip. */
export function registryStatusChip(status: string | undefined | null): {
  label: string
  tone: ChipTone
} {
  switch (status) {
    case 'verified':
      return { label: 'Verified', tone: 'green' }
    case 'unverified':
      return { label: 'Unverified', tone: 'amber' }
    case 'unreachable':
      return { label: 'Unreachable', tone: 'red' }
    default:
      return { label: 'Unknown', tone: 'grey' }
  }
}

/** Per-account run state (job.account_status) as a labelled chip. */
export function accountRunChip(status: string): { label: string; tone: ChipTone } {
  switch (status) {
    case 'queued':
      return { label: 'Queued', tone: 'grey' }
    case 'running':
      return { label: 'Running', tone: 'blue' }
    case 'ok':
      return { label: 'Done', tone: 'green' }
    case 'partial':
      return { label: 'Partial', tone: 'amber' }
    case 'failed':
      return { label: 'Failed', tone: 'red' }
    case 'timed_out':
      return { label: 'Timed out', tone: 'red' }
    default:
      return { label: status, tone: 'amber' }
  }
}
