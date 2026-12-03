import { beforeEach, describe, expect, it } from 'vitest'
import {
  getRequestedBy,
  initialsFromName,
  sanitiseRequestedBy,
  setRequestedBy,
} from './requestedBy'

beforeEach(() => localStorage.clear())

describe('requestedBy', () => {
  it('is empty until the user sets a name', () => {
    expect(getRequestedBy()).toBe('')
    expect(localStorage.length).toBe(0)
  })

  it('sanitises whitespace, control characters and length', () => {
    expect(sanitiseRequestedBy('  Ada \t  Lovelace\n')).toBe('Ada Lovelace')
    expect(sanitiseRequestedBy('a\u0000b\u0007c')).toBe('abc')
    expect(sanitiseRequestedBy('x'.repeat(100))).toHaveLength(60)
    expect(sanitiseRequestedBy('   ')).toBe('')
  })

  it('persists the sanitised value', () => {
    setRequestedBy('  Ada   Lovelace ')
    expect(getRequestedBy()).toBe('Ada Lovelace')
  })

  it('derives initials', () => {
    expect(initialsFromName('')).toBe('?')
    expect(initialsFromName('ada')).toBe('AD')
    expect(initialsFromName('Ada Lovelace')).toBe('AL')
  })
})
