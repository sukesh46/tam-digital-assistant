import type { RegistryAccount, RegistryOrganisation } from './registryTypes'

/** Only accounts the registry has verified are offered to TAMs. */
export function isRecognised(account: RegistryAccount): boolean {
  return account.status === 'verified'
}

/** Organisations reduced to recognised accounts; organisations left empty are dropped. */
export function recognisedOrganisations(
  organisations: RegistryOrganisation[],
): RegistryOrganisation[] {
  return organisations
    .map((o) => ({ ...o, accounts: o.accounts.filter(isRecognised) }))
    .filter((o) => o.accounts.length > 0)
}

export type PickerRow =
  | {
      kind: 'org'
      key: string
      /** Organisation clipped to the accounts currently listed under it. */
      org: RegistryOrganisation
      selected: number
      collapsed: boolean
    }
  | {
      kind: 'account'
      key: string
      orgId: string
      account: RegistryAccount
      management: boolean
    }

function tokens(query: string): string[] {
  return query.toLowerCase().split(/\s+/).filter(Boolean)
}

/** Every token must appear in the account id, name, environment or customer name. */
export function accountMatches(
  account: RegistryAccount,
  org: RegistryOrganisation,
  query: string,
): boolean {
  const ts = tokens(query)
  if (ts.length === 0) return true
  const hay =
    `${account.account_id} ${account.name} ${account.environment || ''} ${org.display_name}`.toLowerCase()
  return ts.every((t) => hay.includes(t))
}

/**
 * Flat, ordered rows for the picker: customers as headers, the management
 * account pinned first under its customer, then recently used accounts, then
 * the rest by name. Customers with recent accounts come first.
 */
export function buildPickerRows(input: {
  organisations: RegistryOrganisation[]
  query: string
  collapsed: (orgId: string) => boolean
  selected: Set<string>
  recent: string[]
}): PickerRow[] {
  const { query, selected, recent } = input
  const searching = tokens(query).length > 0
  const recentRank = new Map(recent.map((id, i) => [id, i]))
  const rank = (id: string) => recentRank.get(id) ?? Number.POSITIVE_INFINITY

  const visible = recognisedOrganisations(input.organisations)
    .map((org) => ({
      org: { ...org, accounts: org.accounts.filter((a) => accountMatches(a, org, query)) },
    }))
    .filter(({ org }) => org.accounts.length > 0)
    .map(({ org }) => ({
      org,
      best: Math.min(...org.accounts.map((a) => rank(a.account_id))),
    }))
    .sort((a, b) => a.best - b.best || a.org.display_name.localeCompare(b.org.display_name))

  const rows: PickerRow[] = []
  for (const { org } of visible) {
    // Searching always shows matches, whatever the section state.
    const collapsed = !searching && input.collapsed(org.org_id)
    rows.push({
      kind: 'org',
      key: `org:${org.org_id}`,
      org,
      selected: org.accounts.filter((a) => selected.has(a.account_id)).length,
      collapsed,
    })
    if (collapsed) continue
    const ordered = [...org.accounts].sort((a, b) => {
      const am = a.account_id === org.management_id ? 0 : 1
      const bm = b.account_id === org.management_id ? 0 : 1
      return (
        am - bm ||
        rank(a.account_id) - rank(b.account_id) ||
        a.name.localeCompare(b.name)
      )
    })
    for (const account of ordered) {
      rows.push({
        kind: 'account',
        key: `acct:${org.org_id}:${account.account_id}`,
        orgId: org.org_id,
        account,
        management: account.account_id === org.management_id,
      })
    }
  }
  return rows
}
