import { describe, expect, it } from 'vitest'
import { SOURCE_ORDER, type Job } from '../api/types'
import { collectionComplete, sourceBars } from './sourceProgress'

const job = (over: Partial<Job> = {}): Job => ({ job_id: 'j', status: 'running', ...over })
const bar = (j: Job, key: string) => sourceBars(j).find((b) => b.key === key)!

describe('sourceBars', () => {
  it('returns eight bars in display order with the display labels', () => {
    const bars = sourceBars(job())
    expect(bars.map((b) => b.key)).toEqual([...SOURCE_ORDER])
    expect(bars.map((b) => b.label)).toEqual([
      'Cost',
      'Commitments',
      'Optimization',
      'Trusted Advisor',
      'Support',
      'Inventory',
      'Security',
      'Cross-account references',
    ])
    expect(bars.every((b) => b.fraction === 0 && b.tone === 'pending')).toBe(true)
  })

  it('shows only the sources the job collects (an SBR has no cross-account bar)', () => {
    const keys = sourceBars(job({ sources_excluded: ['cross_account'] })).map((b) => b.key)
    expect(keys).toHaveLength(7)
    expect(keys).not.toContain('cross_account')
  })

  it('fills with finished units over total, nothing smoothed', () => {
    const j = job({
      source_totals: { inventory: 8, cost: 1 },
      source_progress: { inventory: { a: 'ok', b: 'ok', c: 'ok' }, cost: { payer: 'ok' } },
    })
    expect(bar(j, 'inventory')).toMatchObject({ fraction: 3 / 8, done: 3, total: 8, tone: 'ok' })
    expect(bar(j, 'cost')).toMatchObject({ fraction: 1, total: 1 })
    expect(bar(j, 'security')).toMatchObject({ fraction: 0, tone: 'pending' })
  })

  it('clamps to 0..1', () => {
    const j = job({
      source_totals: { cost: 2 },
      source_progress: { cost: { a: 'ok', b: 'ok', c: 'ok' } },
    })
    expect(bar(j, 'cost')).toMatchObject({ fraction: 1, done: 2 })
  })

  it('is limited when any finished unit is partial, insufficient or denied', () => {
    for (const status of ['partial', 'insufficient', 'denied']) {
      const j = job({
        source_totals: { support: 3 },
        source_progress: { support: { a: 'ok', b: status } },
      })
      expect(bar(j, 'support').tone).toBe('limited')
    }
  })

  it('is unavailable only when every finished unit errored', () => {
    const all = job({
      source_totals: { support: 3 },
      source_progress: { support: { a: 'error', b: 'error' } },
    })
    expect(bar(all, 'support').tone).toBe('unavailable')
    const mixed = job({
      source_totals: { support: 3 },
      source_progress: { support: { a: 'error', b: 'ok' } },
    })
    expect(bar(mixed, 'support').tone).toBe('limited')
  })

  it('falls back to the sources map for older jobs', () => {
    const j = job({
      sources: { cost: { status: 'ok' }, commitments: { status: 'insufficient' }, support: { status: 'error' } },
    })
    expect(bar(j, 'cost')).toMatchObject({ fraction: 1, tone: 'ok', total: null })
    expect(bar(j, 'commitments')).toMatchObject({ fraction: 1, tone: 'limited' })
    expect(bar(j, 'support')).toMatchObject({ fraction: 1, tone: 'unavailable' })
    expect(bar(j, 'inventory')).toMatchObject({ fraction: 0, tone: 'pending' })
  })

  it('uses the sources map for a source the totals do not describe', () => {
    const j = job({
      source_totals: { cost: 1 },
      source_progress: {},
      sources: { security: { status: 'ok' } },
    })
    expect(bar(j, 'cost').fraction).toBe(0)
    expect(bar(j, 'security').fraction).toBe(1)
  })
})

describe('collectionComplete', () => {
  it('needs every bar full', () => {
    const full = Object.fromEntries(SOURCE_ORDER.map((k) => [k, { status: 'ok' }]))
    expect(collectionComplete(sourceBars(job({ sources: full })))).toBe(true)
    expect(collectionComplete(sourceBars(job()))).toBe(false)
  })
})
