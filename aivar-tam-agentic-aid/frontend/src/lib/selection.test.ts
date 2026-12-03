import { describe, expect, it } from 'vitest'
import type { RegistryOrganisation } from './registryTypes'
import {
  clearOrgSelection,
  countSelectedOrgs,
  pruneRemovedAccounts,
  selectAllInOrg,
  toggleAccount,
} from './selection'

const org = (id: string, accounts: string[]): RegistryOrganisation => ({
  org_id: id,
  display_name: id,
  management_id: null,
  management_status: 'verified',
  accounts: accounts.map((account_id) => ({ account_id, name: account_id })),
})

describe('selection', () => {
  it('toggles and respects max', () => {
    expect(toggleAccount([], '1', 2)).toEqual(['1'])
    expect(toggleAccount(['1'], '1', 2)).toEqual([])
    expect(toggleAccount(['1', '2'], '3', 2)).toEqual(['1', '2'])
  })

  it('select all / clear in org', () => {
    const o = org('acme', ['111122223333', '444455556666'])
    expect(selectAllInOrg([], o, 60)).toEqual(['111122223333', '444455556666'])
    expect(clearOrgSelection(['111122223333', '999988887777'], o)).toEqual([
      '999988887777',
    ])
  })

  it('prunes removed accounts', () => {
    const orgs = [org('acme', ['111122223333'])]
    const { next, removed } = pruneRemovedAccounts(
      ['111122223333', '444455556666'],
      orgs,
    )
    expect(next).toEqual(['111122223333'])
    expect(removed).toEqual(['444455556666'])
  })

  it('counts organisations with selection', () => {
    const orgs = [
      org('a', ['111122223333']),
      org('b', ['444455556666']),
    ]
    expect(countSelectedOrgs(['111122223333', '444455556666'], orgs)).toBe(2)
  })
})
