import { describe, expect, it } from 'vitest'
import { managementMode } from './managementMode'
import type { RegistryOrganisation } from './registryTypes'

const orgs: RegistryOrganisation[] = [
  {
    org_id: 'acme',
    display_name: 'Acme',
    management_id: '111122223333',
    management_status: 'verified',
    accounts: [
      { account_id: '444455556666', name: 'A' },
      { account_id: '555566667777', name: 'B' },
    ],
  },
  {
    org_id: 'beta',
    display_name: 'Beta',
    management_id: '999988887777',
    management_status: 'verified',
    accounts: [{ account_id: '777788889999', name: 'C' }],
  },
]

describe('managementMode', () => {
  it('user opted out', () => {
    const r = managementMode(['444455556666'], orgs, false)
    expect(r.mode).toBe(2)
    expect(r.mode_reason).toBe('user_opted_out')
    expect(r.qualifies).toBe(true)
  })

  it('spans organisations', () => {
    const r = managementMode(
      ['444455556666', '777788889999'],
      orgs,
      true,
    )
    expect(r.mode_reason).toBe('spans_organisations')
    expect(r.mode).toBe(2)
  })

  it('verified same org', () => {
    const r = managementMode(
      ['444455556666', '555566667777'],
      orgs,
      true,
    )
    expect(r.mode).toBe(1)
    expect(r.management_id).toBe('111122223333')
    expect(r.mode_reason).toBeNull()
  })

  it('unverified single organisation never qualifies', () => {
    const unverified: RegistryOrganisation[] = [
      { ...orgs[0]!, management_status: 'unverified' },
    ]
    for (const useManagement of [true, false]) {
      const r = managementMode(['444455556666'], unverified, useManagement)
      expect(r.qualifies).toBe(false)
      expect(r.mode).toBe(2)
      expect(r.management_id).toBeNull()
    }
    expect(managementMode(['444455556666'], unverified, true).mode_reason).toBe(
      'management_unverified',
    )
  })

  it('single organisation without a management account does not qualify', () => {
    const none: RegistryOrganisation[] = [{ ...orgs[0]!, management_id: null }]
    expect(managementMode(['444455556666'], none, true).qualifies).toBe(false)
  })

  it('empty selection does not qualify', () => {
    expect(managementMode([], orgs, true).qualifies).toBe(false)
  })
})
