import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './types'

vi.mock('./client', () => ({
  getRegistry: vi.fn(),
  getPortfolio: vi.fn(),
}))

import { getPortfolio, getRegistry } from './client'
import { loadRegistry } from './registry'

const reg = { version: 2, organisations: [] }

beforeEach(() => vi.clearAllMocks())

describe('loadRegistry', () => {
  it('sends the previous ETag and returns the previous snapshot on 304', async () => {
    vi.mocked(getRegistry).mockResolvedValue({ _notModified: true })
    const prev = { data: reg, etag: 'W/"2"' }
    const out = await loadRegistry(prev)
    expect(vi.mocked(getRegistry).mock.calls[0]![1]).toBe('W/"2"')
    expect(out).toBe(prev)
  })

  it('surfaces registry_access_denied instead of falling back', async () => {
    vi.mocked(getRegistry).mockRejectedValue(
      new ApiError('denied', { status: 403, code: 'registry_access_denied' }),
    )
    await expect(loadRegistry(undefined)).rejects.toMatchObject({
      code: 'registry_access_denied',
    })
    expect(getPortfolio).not.toHaveBeenCalled()
  })

  it('falls back to the legacy portfolio only on 404', async () => {
    vi.mocked(getRegistry).mockRejectedValue(new ApiError('nope', { status: 404 }))
    vi.mocked(getPortfolio).mockResolvedValue({
      tam_id: 't',
      customers: [
        { customer_id: 'c', customer_name: 'C', management_id: null, member_account_ids: ['1'] },
      ],
    })
    const out = await loadRegistry(undefined)
    expect(out.data.organisations[0]!.org_id).toBe('c')
    expect(out.data.version).toBe(0)
  })
})
