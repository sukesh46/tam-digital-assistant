import { describe, expect, it } from 'vitest'
import {
  exclusiveEndToMonthInput,
  isValidPeriod,
  lastQuarter,
  monthInputToExclusiveEnd,
  monthInputToStart,
  monthInputValue,
} from './period'

describe('period helpers', () => {
  it('lastQuarter is the previous full calendar quarter', () => {
    expect(lastQuarter(new Date('2026-12-04T10:00:00Z'))).toEqual({
      start: '2026-07-01',
      end: '2026-10-01',
    })
    expect(lastQuarter(new Date('2026-02-10T10:00:00Z'))).toEqual({
      start: '2025-10-01',
      end: '2026-01-01',
    })
  })

  it('converts month inputs', () => {
    expect(monthInputToStart('2026-03')).toBe('2026-03-01')
    expect(monthInputToExclusiveEnd('2026-03')).toBe('2026-04-01')
    expect(monthInputToExclusiveEnd('2026-12')).toBe('2027-01-01')
    expect(monthInputValue('2026-03-01')).toBe('2026-03')
    expect(exclusiveEndToMonthInput('2026-04-01')).toBe('2026-03')
    expect(exclusiveEndToMonthInput('2026-01-01')).toBe('2025-12')
  })

  it('returns null instead of throwing for cleared or invalid month inputs', () => {
    expect(monthInputToStart('')).toBeNull()
    expect(monthInputToExclusiveEnd('')).toBeNull()
    expect(monthInputToStart('2026-13')).toBeNull()
    expect(monthInputToExclusiveEnd('garbage')).toBeNull()
  })

  it('renders an empty month input for an invalid stored date', () => {
    expect(exclusiveEndToMonthInput('')).toBe('')
    expect(exclusiveEndToMonthInput('nonsense')).toBe('')
    expect(monthInputValue('')).toBe('')
  })

  it('validates a period', () => {
    expect(isValidPeriod('2026-01-01', '2026-04-01')).toBe(true)
    expect(isValidPeriod('2026-04-01', '2026-04-01')).toBe(false)
    expect(isValidPeriod('', '2026-04-01')).toBe(false)
    expect(isValidPeriod('2026-01-01', '')).toBe(false)
  })
})
