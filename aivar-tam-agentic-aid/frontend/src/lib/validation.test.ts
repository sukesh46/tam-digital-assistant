import { describe, expect, it } from 'vitest'
import { generateBlocker } from './validation'

const ok = {
  accountCount: 2,
  maxAccounts: 60,
  customerName: 'Acme',
  periodStart: '2026-01-01',
  periodEnd: '2026-04-01',
}

describe('generateBlocker', () => {
  it('returns null when valid', () => {
    expect(generateBlocker(ok)).toBeNull()
  })
  it('requires an account', () => {
    expect(generateBlocker({ ...ok, accountCount: 0 })).toMatch(/at least one account/i)
  })
  it('explains the account limit', () => {
    expect(generateBlocker({ ...ok, accountCount: 5, maxAccounts: 3 })).toMatch(
      /limit of 3 accounts/i,
    )
  })
  it('requires a name within 80 characters', () => {
    expect(generateBlocker({ ...ok, customerName: '  ' })).toMatch(/customer name/i)
    expect(generateBlocker({ ...ok, customerName: 'x'.repeat(81) })).toMatch(/80/)
  })
  it('requires a valid period', () => {
    expect(generateBlocker({ ...ok, periodStart: '' })).toMatch(/period/i)
    expect(generateBlocker({ ...ok, periodEnd: '2026-01-01' })).toMatch(/period/i)
  })
})
