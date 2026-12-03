import type { RegistryOrganisation } from './registryTypes'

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
  return organisations
    .filter((org) => {
      if (filters.orgIds.length && !filters.orgIds.includes(org.org_id)) {
        return false
      }
      return true
    })
    .map((org) => {
      const accounts = org.accounts.filter((acct) => {
        if (
          filters.statuses.length &&
          !filters.statuses.includes(String(acct.status || 'verified'))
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
        const hay = `${acct.name} ${acct.account_id} ${org.display_name}`.toLowerCase()
        return hay.includes(q)
      })
      // Keep org if name matches even with zero account hits, when searching orgs.
      if (q && accounts.length === 0) {
        if (org.display_name.toLowerCase().includes(q) || org.org_id.toLowerCase().includes(q)) {
          return { ...org, accounts: org.accounts }
        }
        return { ...org, accounts: [] }
      }
      return { ...org, accounts }
    })
    .filter((org) => {
      if (q) return org.accounts.length > 0 || org.display_name.toLowerCase().includes(q)
      return true
    })
}

export function countVisibleAccounts(orgs: RegistryOrganisation[]): number {
  return orgs.reduce((n, o) => n + o.accounts.length, 0)
}
