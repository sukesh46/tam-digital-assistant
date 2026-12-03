import { describe, expect, it } from 'vitest'
import { registryDiff } from './registryDiff'
import type { RegistryOrganisation } from './registryTypes'

const sample = (ids: string[]): RegistryOrganisation[] => [
  {
    org_id: 'acme',
    display_name: 'Acme',
    management_id: null,
    management_status: 'verified',
    accounts: ids.map((account_id) => ({ account_id, name: account_id })),
  },
]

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
