import { ApiError } from '../api/types'
import type { RegistryOrganisation } from './registryTypes'

/** Backend `management_is_member`: the chosen management account is a member. */
export interface MgmtBanner {
  member: string
  suggested?: string
}

/** offending_ids[0] = member account, [1] = suggested management account. */
export function parseManagementIsMember(err: unknown): MgmtBanner | null {
  if (!(err instanceof ApiError) || err.code !== 'management_is_member') return null
  return { member: err.offending_ids[0] || '', suggested: err.offending_ids[1] }
}

/** One-click fix is offered only when the suggestion is the customer's verified management account. */
export function canUseSuggested(
  banner: MgmtBanner,
  org: RegistryOrganisation | undefined,
): boolean {
  return Boolean(
    banner.suggested &&
      org &&
      org.management_status === 'verified' &&
      org.management_id === banner.suggested,
  )
}
