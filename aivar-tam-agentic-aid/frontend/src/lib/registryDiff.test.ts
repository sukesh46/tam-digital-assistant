import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  loadSeen,
  newAccountIds,
  registryDiff,
  saveSeen,
} from './registryDiff'
import type { RegistryOrganisation, RegistryResponse } from './registryTypes'

const sample = (ids: string[]): RegistryOrganisation[] => [
  {
    org_id: 'acme',
    display_name: 'Acme',
    management_id: null,
    management_status: 'verified',
    accounts: ids.map((account_id) => ({ account_id, name: account_id })),
  },
]

const registry = (version: number, ids: string[]): RegistryResponse => ({
  version,
  organisations: sample(ids),
})

beforeEach(() => localStorage.clear())

describe('registryDiff', () => {
  it('detects added and removed', () => {
    const { added, removed } = registryDiff(
      sample(['111122223333']),
      sample(['111122223333', '444455556666']),
    )
    expect(added).toEqual(['444455556666'])
    expect(removed).toEqual([])
  })
})

describe('newAccountIds', () => {
  it('marks nothing on the first visit (no baseline)', () => {
    expect(newAccountIds(registry(1, ['111122223333']), null).size).toBe(0)
  })

  it('marks accounts added since the last seen snapshot', () => {
    const seen = { version: 1, ids: ['111122223333'] }
    const out = newAccountIds(registry(2, ['111122223333', '444455556666']), seen)
    expect([...out]).toEqual(['444455556666'])
  })

  it('marks nothing when the registry is unchanged', () => {
    const seen = { version: 2, ids: ['111122223333'] }
    expect(newAccountIds(registry(2, ['111122223333']), seen).size).toBe(0)
  })

  it('ignores removed accounts', () => {
    const seen = { version: 1, ids: ['111122223333', '444455556666'] }
    expect(newAccountIds(registry(2, ['111122223333']), seen).size).toBe(0)
  })
})

describe('seen persistence', () => {
  it('round-trips and clears the pill baseline after a visit', () => {
    expect(loadSeen()).toBeNull()
    saveSeen(registry(3, ['111122223333', '444455556666']))
    expect(loadSeen()).toEqual({
      version: 3,
      ids: ['111122223333', '444455556666'],
    })
  })

  it('tolerates corrupt storage', () => {
    localStorage.setItem('aivar-tam-registry-seen', '{nope')
    expect(loadSeen()).toBeNull()
  })

  it('does not throw when storage is unavailable', () => {
    const spy = vi.spyOn(localStorage, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    try {
      expect(() => saveSeen(registry(1, []))).not.toThrow()
    } finally {
      spy.mockRestore()
    }
  })
})
