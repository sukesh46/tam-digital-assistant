import { describe, expect, it } from 'vitest'
import type { Job } from '../api/types'
import { SOURCE_ORDER } from '../api/types'
import {
  accountProgress,
  sourceCounts,
  sourceCountsSummary,
  sourcesProgress,
} from './progress'

const job = (over: Partial<Job>): Job => ({ job_id: 'j', status: 'running', ...over })

describe('SOURCE_ORDER', () => {
  it('includes all eight source keys', () => {
    expect(SOURCE_ORDER).toHaveLength(8)
    expect(SOURCE_ORDER).toContain('cross_account')
  })
})

describe('accountProgress', () => {
  it('reads numeric done/total and account_status in account order', () => {
    const p = accountProgress(
      job({
        account_ids: ['b', 'a'],
        accounts_done: 1,
        accounts_total: 2,
        account_status: { a: 'ok', b: 'running' },
      }),
    )
    expect(p.done).toBe(1)
    expect(p.total).toBe(2)
    expect(p.rows).toEqual([
      { id: 'b', status: 'running' },
      { id: 'a', status: 'ok' },
    ])
  })

  it('tolerates string numbers', () => {
    const p = accountProgress(job({ accounts_done: '3', accounts_total: '4' }))
    expect(p.done).toBe(3)
    expect(p.total).toBe(4)
  })

  it('falls back to account_ids length and queued rows', () => {
    const p = accountProgress(job({ account_ids: ['a', 'b'], accounts_done: 0 }))
    expect(p.total).toBe(2)
    expect(p.rows).toEqual([
      { id: 'a', status: 'queued' },
      { id: 'b', status: 'queued' },
    ])
  })

  it('handles missing fields', () => {
    const p = accountProgress(undefined)
    expect(p).toEqual({ done: 0, total: 0, rows: [] })
  })

  it('never reports done above total', () => {
    const p = accountProgress(job({ accounts_done: 9, accounts_total: 2 }))
    expect(p.done).toBe(2)
  })

  it('still understands the legacy accounts_done map', () => {
    const p = accountProgress(
      job({ account_ids: ['a', 'b'], accounts_done: { a: 'ok' } }),
    )
    expect(p.done).toBe(1)
    expect(p.rows.find((r) => r.id === 'a')!.status).toBe('ok')
  })
})

describe('sourcesProgress', () => {
  it('uses eight as the denominator, not seven', () => {
    expect(sourcesProgress(job({}))).toEqual({ ok: 0, total: 8 })
    const sources = Object.fromEntries(
      SOURCE_ORDER.map((k, i) => [k, { status: i < 3 ? 'ok' : 'insufficient' }]),
    )
    expect(sourcesProgress(job({ sources }))).toEqual({ ok: 3, total: 8 })
  })

  it('counts unknown extra keys in the denominator', () => {
    expect(
      sourcesProgress(job({ sources: { novel: { status: 'ok' } } })),
    ).toEqual({ ok: 1, total: 9 })
  })
})

describe('sourceCounts / summary', () => {
  it('buckets statuses', () => {
    const c = sourceCounts({
      cost: { status: 'ok' },
      support: { status: 'partial' },
      inventory: { status: 'insufficient' },
      security: { status: 'denied' },
      cross_account: { status: 'weird' },
    })
    expect(c).toEqual({ ok: 1, partial: 1, insufficient: 1, error: 1, other: 1 })
    expect(sourceCountsSummary(c)).toBe(
      'Source status: 1 collected, 1 partial, 1 limited, 1 error, 1 other',
    )
  })
})
