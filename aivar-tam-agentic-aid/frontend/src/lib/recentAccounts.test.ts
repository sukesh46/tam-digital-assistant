import { describe, expect, it } from 'vitest'
import { loadRecent, rememberRecent } from './recentAccounts'

describe('recentAccounts', () => {
  it('starts empty and survives corrupt storage', () => {
    expect(loadRecent()).toEqual([])
    localStorage.setItem('aivar-tam-recent-accounts', '{oops')
    expect(loadRecent()).toEqual([])
  })

  it('puts the newest first, deduplicates and caps the list', () => {
    rememberRecent(['a', 'b'])
    expect(rememberRecent(['c', 'a'])).toEqual(['c', 'a', 'b'])
    const many = Array.from({ length: 30 }, (_, i) => `id${i}`)
    expect(rememberRecent(many)).toHaveLength(12)
    expect(loadRecent()[0]).toBe('id0')
  })
})
