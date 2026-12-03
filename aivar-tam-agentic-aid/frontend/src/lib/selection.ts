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

/** Select every account in an organisation up to the cap; reports what the cap skipped. */
export function selectAllInOrgCapped(
  selected: string[],
  org: RegistryOrganisation,
  maxAccounts: number,
): { next: string[]; added: number; skipped: number } {
  const set = new Set(selected)
  let added = 0
  let skipped = 0
  for (const { account_id } of org.accounts) {
    if (set.has(account_id)) continue
    if (set.size >= maxAccounts) {
      skipped += 1
    } else {
      set.add(account_id)
      added += 1
    }
  }
  return { next: [...set], added, skipped }
}

/** User-facing note when the cap limited "Select all"; '' when nothing was skipped. */
export function selectAllCapMessage(r: {
  added: number
  skipped: number
  maxAccounts: number
}): string {
  if (r.skipped === 0) return ''
  return `Only ${r.added} of ${r.added + r.skipped} accounts were added; the limit is ${r.maxAccounts} accounts per review.`
}

export function selectAllInOrg(
  selected: string[],
  org: RegistryOrganisation,
  maxAccounts: number,
): string[] {
  return selectAllInOrgCapped(selected, org, maxAccounts).next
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
