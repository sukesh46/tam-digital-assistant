import { SOURCE_ORDER, type Job } from '../api/types'

function toCount(v: unknown): number | null {
  const n = typeof v === 'string' && v.trim() === '' ? NaN : Number(v)
  return Number.isFinite(n) && n >= 0 ? Math.floor(n) : null
}

export interface AccountProgress {
  done: number
  total: number
  rows: { id: string; status: string }[]
}

/**
 * Per-account progress from the job contract: numeric `accounts_done` /
 * `accounts_total` and `account_status` map. Tolerates string numbers and the
 * legacy `accounts_done` id map.
 */
export function accountProgress(job: Job | undefined): AccountProgress {
  if (!job) return { done: 0, total: 0, rows: [] }
  const legacy =
    job.accounts_done && typeof job.accounts_done === 'object'
      ? job.accounts_done
      : undefined
  const statusMap: Record<string, string> = {
    ...(legacy || {}),
    ...(job.account_status || {}),
  }
  const ids = job.account_ids || []
  const order = [...ids, ...Object.keys(statusMap).filter((k) => !ids.includes(k))]
  const rows = order.map((id) => ({ id, status: String(statusMap[id] ?? 'queued') }))

  const total = toCount(job.accounts_total) ?? (ids.length || rows.length)
  const done = legacy ? Object.keys(legacy).length : (toCount(job.accounts_done) ?? 0)
  return { done: total ? Math.min(done, total) : done, total, rows }
}

/** ok / total across the shared source keys plus any extra keys the job reports. */
export function sourcesProgress(job: Job | undefined): { ok: number; total: number } {
  const sources = job?.sources || {}
  const keys = new Set<string>([...SOURCE_ORDER, ...Object.keys(sources)])
  const ok = [...keys].filter((k) => sources[k]?.status === 'ok').length
  return { ok, total: keys.size }
}

export interface SourceCounts {
  ok: number
  partial: number
  insufficient: number
  error: number
  other: number
}

export function sourceCounts(sources: Job['sources']): SourceCounts {
  const c: SourceCounts = { ok: 0, partial: 0, insufficient: 0, error: 0, other: 0 }
  for (const s of Object.values(sources || {})) {
    const st = String(s.status || '')
    if (st === 'ok') c.ok += 1
    else if (st === 'partial') c.partial += 1
    else if (st === 'insufficient') c.insufficient += 1
    else if (st === 'error' || st === 'denied') c.error += 1
    else c.other += 1
  }
  return c
}

export function sourceCountsSummary(c: SourceCounts): string {
  return `Source status: ${c.ok} collected, ${c.partial} partial, ${c.insufficient} limited, ${c.error} error, ${c.other} other`
}
