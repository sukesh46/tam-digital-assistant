import { describe, expect, it } from 'vitest'
import {
  countVisibleAccounts,
  emptyFilters,
  filterOptions,
  filterOrganisations,
} from './filter'
import type { RegistryOrganisation } from './registryTypes'

const orgs: RegistryOrganisation[] = [
  {
    org_id: 'acme',
    display_name: 'Acme Corp',
    management_id: null,
    management_status: 'verified',
    accounts: [
      { account_id: '111122223333', name: 'prod-api', environment: 'prod', status: 'verified' },
      { account_id: '444455556666', name: 'dev-api', environment: 'dev', status: 'unverified' },
    ],
  },
]

describe('filterOrganisations', () => {
  it('searches name and id', () => {
    const f = { ...emptyFilters(), query: 'prod' }
    const out = filterOrganisations(orgs, f)
    expect(out[0]!.accounts.map((a) => a.account_id)).toEqual(['111122223333'])
    expect(countVisibleAccounts(out)).toBe(1)
  })

  it('filters environment', () => {
    const f = { ...emptyFilters(), environments: ['dev'] }
    const out = filterOrganisations(orgs, f)
    expect(out[0]!.accounts).toHaveLength(1)
    expect(out[0]!.accounts[0]!.account_id).toBe('444455556666')
  })

  it('keeps status filters applied when the query matches the organisation name', () => {
    const f = { ...emptyFilters(), query: 'acme', statuses: ['unreachable'] }
    expect(filterOrganisations(orgs, f)).toEqual([])
  })

  it('applies environment filters when the query matches the organisation name', () => {
    const f = { ...emptyFilters(), query: 'acme corp', environments: ['dev'] }
    const out = filterOrganisations(orgs, f)
    expect(out).toHaveLength(1)
    expect(out[0]!.accounts.map((a) => a.account_id)).toEqual(['444455556666'])
  })

  it('applies the organisation filter', () => {
    const f = { ...emptyFilters(), orgIds: ['other'] }
    expect(filterOrganisations(orgs, f)).toEqual([])
  })

  it('matches the organisation id too', () => {
    const f = { ...emptyFilters(), query: 'acme' }
    expect(countVisibleAccounts(filterOrganisations(orgs, f))).toBe(2)
  })

  it('derives filter options from the data', () => {
    expect(filterOptions(orgs)).toEqual({
      orgs: [{ org_id: 'acme', display_name: 'Acme Corp' }],
      statuses: ['unverified', 'verified'],
      environments: ['dev', 'prod'],
    })
  })
})
