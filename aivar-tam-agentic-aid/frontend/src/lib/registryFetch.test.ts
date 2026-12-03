import { describe, expect, it } from 'vitest'
import {
  etagFor,
  mergeRegistryResult,
  portfolioToRegistry,
  type RegistrySnapshot,
} from './registryFetch'
import type { RegistryResponse } from './registryTypes'

const reg = (version: number): RegistryResponse => ({
  version,
  organisations: [
    {
      org_id: 'acme',
      display_name: 'Acme',
      management_id: null,
      management_status: 'verified',
      accounts: [{ account_id: '111122223333', name: 'a' }],
    },
  ],
})

describe('mergeRegistryResult', () => {
  it('keeps previous snapshot on 304 and never stores the marker', () => {
    const prev: RegistrySnapshot = { data: reg(3), etag: '"3"' }
    const next = mergeRegistryResult(prev, { _notModified: true })
    expect(next).toBe(prev)
    expect(next.data.organisations).toHaveLength(1)
    expect(next.data).not.toHaveProperty('_notModified')
  })

  it('throws when 304 arrives without a previous snapshot', () => {
    expect(() => mergeRegistryResult(undefined, { _notModified: true })).toThrow()
  })

  it('stores fresh data with its ETag and strips transport fields', () => {
    const next = mergeRegistryResult(undefined, { ...reg(4), _etag: '"4"' })
    expect(next.etag).toBe('"4"')
    expect(next.data.version).toBe(4)
    expect(next.data).not.toHaveProperty('_etag')
  })

  it('falls back to the version as ETag when the header is hidden', () => {
    expect(mergeRegistryResult(undefined, reg(7)).etag).toBe('"7"')
  })

  it('keeps weak ETags verbatim so If-None-Match round-trips', () => {
    expect(etagFor({ ...reg(2), _etag: 'W/"2"' })).toBe('W/"2"')
  })
})

describe('portfolioToRegistry', () => {
  it('does not fabricate verified management or account status', () => {
    const out = portfolioToRegistry({
      tam_id: 't',
      customers: [
        {
          customer_id: 'c1',
          customer_name: 'C1',
          management_id: '111122223333',
          member_account_ids: ['444455556666'],
        },
      ],
    })
    expect(out.version).toBe(0)
    expect(out.organisations[0]!.management_status).toBe('unverified')
    expect(out.organisations[0]!.accounts[0]!.status).toBe('unverified')
  })
})
