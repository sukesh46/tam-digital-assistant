import type { RegistryOrganisation } from './registryTypes'

/** Toggle one account in/out of the selection (hard-capped). */
export function toggleAccount(
  selected: string[],
  accountId: string,
  maxAccounts: number,
): string[] {
  if (selected.includes(accountId)) {
    return selected.filter((id) => id !== accountId)
  }
  if (selected.length >= maxAccounts) return selected
  return [...selected, accountId]
}

export function selectAllInOrg(
  selected: string[],
  org: RegistryOrganisation,
  maxAccounts: number,
): string[] {
  const ids = org.accounts.map((a) => a.account_id)
  const set = new Set(selected)
  for (const id of ids) {
    if (set.size >= maxAccounts) break
    set.add(id)
  }
  return [...set]
}

export function clearOrgSelection(
  selected: string[],
  org: RegistryOrganisation,
): string[] {
  const drop = new Set(org.accounts.map((a) => a.account_id))
  return selected.filter((id) => !drop.has(id))
}

/** Drop accounts that disappeared from the registry. */
export function pruneRemovedAccounts(
  selected: string[],
  organisations: RegistryOrganisation[],
): { next: string[]; removed: string[] } {
  const known = new Set(
    organisations.flatMap((o) => o.accounts.map((a) => a.account_id)),
  )
  const removed = selected.filter((id) => !known.has(id))
  return { next: selected.filter((id) => known.has(id)), removed }
}

export function countSelectedOrgs(
  selected: string[],
  organisations: RegistryOrganisation[],
): number {
  let n = 0
  for (const org of organisations) {
    if (org.accounts.some((a) => selected.includes(a.account_id))) n += 1
  }
  return n
}
