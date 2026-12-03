import { describe, expect, it } from 'vitest'
import type { RegistryOrganisation } from './registryTypes'
import {
  clearOrgSelection,
  countSelectedOrgs,
  pruneRemovedAccounts,
  selectAllCapMessage,
  selectAllInOrg,
  selectAllInOrgCapped,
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

  it('reports how many accounts the cap skipped', () => {
    const o = org('acme', ['1', '2', '3', '4'])
    const r = selectAllInOrgCapped(['9'], o, 3)
    expect(r.next).toEqual(['9', '1', '2'])
    expect(r.skipped).toBe(2)
    expect(selectAllInOrgCapped([], o, 10).skipped).toBe(0)
  })

  it('does not count already selected accounts as skipped', () => {
    const o = org('acme', ['1', '2'])
    expect(selectAllInOrgCapped(['1', '2'], o, 2).skipped).toBe(0)
  })

  it('prunes everything when the registry becomes empty', () => {
    const { next, removed } = pruneRemovedAccounts(['1', '2'], [])
    expect(next).toEqual([])
    expect(removed).toEqual(['1', '2'])
  })

  it('explains when the cap limited select all', () => {
    expect(selectAllCapMessage({ added: 2, skipped: 1, maxAccounts: 2 })).toBe(
      'Only 2 of 3 accounts were added; the limit is 2 accounts per review.',
    )
    expect(selectAllCapMessage({ added: 3, skipped: 0, maxAccounts: 60 })).toBe('')
  })
})
