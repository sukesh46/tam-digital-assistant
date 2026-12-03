import type { RegistryOrganisation } from './registryTypes'

export const MULTI_ORG_NAME = 'Selected customers'

/**
 * Name pre-filled on the deck: the organisation's name when the selection
 * resolves to a single organisation, a generic editable name for several.
 */
export function suggestedCustomerName(
  selection: string[],
  organisations: RegistryOrganisation[],
): string {
  const chosen = new Set(selection)
  const orgs = organisations.filter((o) =>
    o.accounts.some((a) => chosen.has(a.account_id)),
  )
  if (orgs.length === 0) return ''
  if (orgs.length === 1) return orgs[0]!.display_name
  return MULTI_ORG_NAME
}
