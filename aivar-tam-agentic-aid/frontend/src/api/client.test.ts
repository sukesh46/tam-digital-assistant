import { afterEach, describe, expect, it, vi } from 'vitest'
import { getRegistry } from './client'

afterEach(() => vi.unstubAllGlobals())

function stubFetch(registryRes: Response) {
  const fetchMock = vi.fn(async (url: string, _init?: RequestInit) =>
    url.endsWith('/config.json')
      ? new Response(JSON.stringify({ apiBase: '/api' }), { status: 200 })
      : registryRes,
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('getRegistry', () => {
  it('sends If-None-Match and reports 304 as not modified', async () => {
    const fetchMock = stubFetch(new Response(null, { status: 304 }))
    const out = await getRegistry(undefined, 'W/"5"')
    expect(out).toMatchObject({ _notModified: true })
    const call = fetchMock.mock.calls.find(([u]) => String(u).endsWith('/registry'))!
    const headers = call[1]!.headers as Record<string, string>
    expect(headers['If-None-Match']).toBe('W/"5"')
  })

  it('returns the body and ETag on 200', async () => {
    stubFetch(
      new Response(JSON.stringify({ version: 5, organisations: [] }), {
        status: 200,
        headers: { ETag: '"5"' },
      }),
    )
    const out = await getRegistry()
    expect(out).toMatchObject({ version: 5, _etag: '"5"' })
  })
})
