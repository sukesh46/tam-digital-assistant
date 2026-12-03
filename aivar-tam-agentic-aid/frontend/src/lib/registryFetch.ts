import type { PortfolioResponse } from '../api/types'
import type { RegistryResponse } from './registryTypes'

/** What the UI keeps for the registry: the data plus the ETag that produced it. */
export interface RegistrySnapshot {
  data: RegistryResponse
  etag?: string
}

/** Raw transport result of GET /registry. */
export type RegistryResult =
  | { _notModified: true; _etag?: string }
  | (RegistryResponse & { _etag?: string; _notModified?: false })

/**
 * ETag to send as If-None-Match next time. Weak ETags (W/"3") are kept
 * verbatim, which is valid for If-None-Match. When the header is not exposed
 * (CORS), fall back to the documented `"<version>"` form.
 */
export function etagFor(res: RegistryResponse & { _etag?: string }): string {
  return res._etag || `"${res.version}"`
}

/**
 * Combine a transport result with the previous snapshot. A 304 keeps the
 * previous snapshot (same reference, so the list never blanks or re-renders).
 */
export function mergeRegistryResult(
  prev: RegistrySnapshot | undefined,
  res: RegistryResult,
): RegistrySnapshot {
  if (res._notModified) {
    if (!prev) throw new Error('Registry returned 304 without a cached copy')
    return prev
  }
  const { _etag, _notModified, ...data } = res
  void _notModified
  return { data, etag: etagFor({ ...data, _etag }) }
}

/**
 * Legacy /portfolio has no verification information, so nothing is claimed
 * as verified: management and account status stay `unverified`.
 */
export function portfolioToRegistry(p: PortfolioResponse): RegistryResponse {
  return {
    version: 0,
    organisations: (p.customers || []).map((c) => ({
      org_id: c.customer_id,
      display_name: c.customer_name,
      management_id: c.management_id,
      management_status: 'unverified',
      accounts: c.member_account_ids.map((account_id) => ({
        account_id,
        name: account_id,
        status: 'unverified',
      })),
    })),
  }
}
