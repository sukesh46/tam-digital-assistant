import { describe, expect, it } from 'vitest'
import { ApiError } from '../api/types'
import { canUseSuggested, parseManagementIsMember } from './managementError'
import type { RegistryOrganisation } from './registryTypes'

const org: RegistryOrganisation = {
  org_id: 'acme',
  display_name: 'Acme',
  management_id: '111122223333',
  management_status: 'verified',
  accounts: [],
}

describe('parseManagementIsMember', () => {
  it('reads member and suggested management from offending_ids', () => {
    const err = new ApiError('x', {
      status: 400,
      code: 'management_is_member',
      offending_ids: ['444455556666', '111122223333'],
    })
    expect(parseManagementIsMember(err)).toEqual({
      member: '444455556666',
      suggested: '111122223333',
    })
  })

  it('tolerates a missing suggestion', () => {
    const err = new ApiError('x', {
      status: 400,
      code: 'management_is_member',
      offending_ids: ['444455556666'],
    })
    expect(parseManagementIsMember(err)).toEqual({
      member: '444455556666',
      suggested: undefined,
    })
  })

  it('ignores other errors', () => {
    expect(
      parseManagementIsMember(new ApiError('x', { status: 400, code: 'other' })),
    ).toBeNull()
    expect(parseManagementIsMember(new Error('boom'))).toBeNull()
  })
})

describe('canUseSuggested', () => {
  it('is true only when the suggestion is the verified customer management account', () => {
    const banner = { member: '444455556666', suggested: '111122223333' }
    expect(canUseSuggested(banner, org)).toBe(true)
    expect(canUseSuggested({ ...banner, suggested: '999900001111' }, org)).toBe(false)
    expect(canUseSuggested(banner, { ...org, management_status: 'unverified' })).toBe(false)
    expect(canUseSuggested(banner, undefined)).toBe(false)
    expect(canUseSuggested({ member: 'x' }, org)).toBe(false)
  })
})
