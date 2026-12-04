import { SOURCE_ORDER, type Job } from '../api/types'

export const PROGRESS_LABELS: Record<string, string> = {
  cost: 'Cost',
  commitments: 'Commitments',
  optimization: 'Optimization',
  trusted_advisor: 'Trusted Advisor',
  support: 'Support',
  inventory: 'Inventory',
  security: 'Security',
  cross_account: 'Cross-account references',
}

export type BarTone = 'pending' | 'ok' | 'limited' | 'unavailable'

export interface SourceBar {
  key: string
  label: string
  /** Fill, 0..1. */
  fraction: number
  /** Units finished / needed; null when the job did not report units. */
  done: number | null
  total: number | null
  tone: BarTone
}

const LIMITED = new Set(['partial', 'insufficient', 'denied'])

function toneOf(statuses: string[]): BarTone {
  if (statuses.length === 0) return 'pending'
  if (statuses.every((s) => s === 'error')) return 'unavailable'
  if (statuses.some((s) => s === 'error' || LIMITED.has(s))) return 'limited'
  return 'ok'
}

const clamp01 = (n: number) => Math.min(1, Math.max(0, n))

/**
 * One bar per source, in display order. Fill is the real share of units the
 * job reports as finished; jobs without `source_totals` / `source_progress`
 * fall back to the `sources` map (any status means that source is finished).
 */
export function sourceBars(job: Job | undefined): SourceBar[] {
  // Sources this report does not collect (an SBR has no cross-account source) get
  // no bar. Older jobs carry no such list and show every source.
  const excluded = new Set(job?.sources_excluded ?? [])
  return SOURCE_ORDER.filter((key) => !excluded.has(key)).map((key) => {
    const label = PROGRESS_LABELS[key] ?? key
    const total = job?.source_totals?.[key]
    const units = job?.source_progress?.[key]
    if (typeof total === 'number' && total > 0 && Number.isFinite(total)) {
      const finished = Object.values(units ?? {}).map(String)
      return {
        key,
        label,
        fraction: clamp01(finished.length / total),
        done: Math.min(finished.length, total),
        total,
        tone: toneOf(finished),
      }
    }
    const status = job?.sources?.[key]?.status
    if (!status) {
      return { key, label, fraction: 0, done: null, total: null, tone: 'pending' as const }
    }
    return {
      key,
      label,
      fraction: 1,
      done: null,
      total: null,
      tone: toneOf([String(status)]),
    }
  })
}

export function collectionComplete(bars: SourceBar[]): boolean {
  return bars.every((b) => b.fraction >= 1)
}
