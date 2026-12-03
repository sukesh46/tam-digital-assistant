import type { RegistryOrganisation, RegistryResponse } from './registryTypes'

const STORAGE_KEY = 'aivar-tam-registry-seen'

/** What the user had seen the last time they left New Review. */
export interface SeenSnapshot {
  version: number
  ids: string[]
}

export function loadSeen(): SeenSnapshot | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<SeenSnapshot>
    if (!parsed || !Array.isArray(parsed.ids)) return null
    return {
      version: Number(parsed.version) || 0,
      ids: parsed.ids.map(String),
    }
  } catch {
    return null
  }
}

export function saveSeen(registry: RegistryResponse): void {
  try {
    const ids = registry.organisations.flatMap((o) =>
      o.accounts.map((a) => a.account_id),
    )
    const snap: SeenSnapshot = { version: registry.version, ids }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(snap))
  } catch {
    /* ignore */
  }
}

/**
 * Accounts present in the registry but not in the user's last seen snapshot.
 * Without a snapshot (first visit) nothing is marked: there is no baseline.
 */
export function newAccountIds(
  registry: RegistryResponse,
  seen: SeenSnapshot | null,
): Set<string> {
  if (!seen) return new Set()
  const known = new Set(seen.ids)
  const fresh = new Set<string>()
  for (const org of registry.organisations) {
    for (const a of org.accounts) {
      if (!known.has(a.account_id)) fresh.add(a.account_id)
    }
  }
  return fresh
}

/** Compare two registry payloads; return account IDs present only in `next`. */
export function registryDiff(
  prev: RegistryOrganisation[] | null,
  next: RegistryOrganisation[],
): { added: string[]; removed: string[] } {
  const prevIds = new Set(
    (prev || []).flatMap((o) => o.accounts.map((a) => a.account_id)),
  )
  const nextIds = new Set(next.flatMap((o) => o.accounts.map((a) => a.account_id)))
  const added = [...nextIds].filter((id) => !prevIds.has(id))
  const removed = [...prevIds].filter((id) => !nextIds.has(id))
  return { added, removed }
}
