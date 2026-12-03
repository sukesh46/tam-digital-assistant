import type { RegistryAccount, RegistryOrganisation } from './registryTypes'

export interface RegistryFilters {
  query: string
  orgIds: string[]
  statuses: string[]
  environments: string[]
}

export function emptyFilters(): RegistryFilters {
  return { query: '', orgIds: [], statuses: [], environments: [] }
}

export function filterOrganisations(
  organisations: RegistryOrganisation[],
  filters: RegistryFilters,
): RegistryOrganisation[] {
  const q = filters.query.trim().toLowerCase()
  const accountFilters = filters.statuses.length > 0 || filters.environments.length > 0
  const result: RegistryOrganisation[] = []
  for (const org of organisations) {
    if (filters.orgIds.length && !filters.orgIds.includes(org.org_id)) continue
    const accounts = org.accounts.filter((acct) => {
      if (
        filters.statuses.length &&
        !filters.statuses.includes(accountStatus(acct))
      ) {
        return false
      }
      if (
        filters.environments.length &&
        !filters.environments.includes(String(acct.environment || ''))
      ) {
        return false
      }
      if (!q) return true
      const hay =
        `${acct.name} ${acct.account_id} ${org.display_name} ${org.org_id}`.toLowerCase()
      return hay.includes(q)
    })
    // Status/environment filters always apply to accounts. An organisation
    // with no surviving accounts stays visible only when nothing narrows the
    // accounts (so empty organisations can still be found by name).
    const keepEmpty =
      !accountFilters &&
      (!q ||
        org.display_name.toLowerCase().includes(q) ||
        org.org_id.toLowerCase().includes(q))
    if (accounts.length > 0 || keepEmpty) result.push({ ...org, accounts })
  }
  return result
}

export function accountStatus(acct: RegistryAccount): string {
  return String(acct.status || 'unknown')
}

export interface FilterOptions {
  orgs: { org_id: string; display_name: string }[]
  statuses: string[]
  environments: string[]
}

/** Distinct filter choices present in the data (sorted, stable). */
export function filterOptions(organisations: RegistryOrganisation[]): FilterOptions {
  const statuses = new Set<string>()
  const environments = new Set<string>()
  for (const org of organisations) {
    for (const a of org.accounts) {
      statuses.add(accountStatus(a))
      if (a.environment) environments.add(String(a.environment))
    }
  }
  return {
    orgs: organisations.map((o) => ({ org_id: o.org_id, display_name: o.display_name })),
    statuses: [...statuses].sort(),
    environments: [...environments].sort(),
  }
}

export function countVisibleAccounts(orgs: RegistryOrganisation[]): number {
  return orgs.reduce((n, o) => n + o.accounts.length, 0)
}
