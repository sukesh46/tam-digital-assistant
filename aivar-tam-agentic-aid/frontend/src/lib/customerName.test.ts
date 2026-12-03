import { describe, expect, it } from 'vitest'
import { suggestedCustomerName } from './customerName'
import type { RegistryOrganisation } from './registryTypes'

const org = (id: string, name: string, accounts: string[]): RegistryOrganisation => ({
  org_id: id,
  display_name: name,
  management_id: null,
  management_status: 'verified',
  accounts: accounts.map((account_id) => ({ account_id, name: account_id })),
})
const orgs = [org('a', 'Acme', ['1', '2']), org('b', 'Beta', ['3'])]

describe('suggestedCustomerName', () => {
  it('is empty without a selection', () => {
    expect(suggestedCustomerName([], orgs)).toBe('')
  })
  it('uses the organisation name for a single organisation', () => {
    expect(suggestedCustomerName(['1', '2'], orgs)).toBe('Acme')
  })
  it('follows the selection when it moves organisation', () => {
    expect(suggestedCustomerName(['3'], orgs)).toBe('Beta')
  })
  it('uses a generic name for several organisations', () => {
    expect(suggestedCustomerName(['1', '3'], orgs)).toBe('Selected customers')
  })
})
