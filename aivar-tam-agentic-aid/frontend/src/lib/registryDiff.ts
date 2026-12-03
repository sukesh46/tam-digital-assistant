import type { RegistryOrganisation, RegistryResponse } from './registryTypes'

const STORAGE_KEY = 'aivar-tam-registry-last-seen-version'

export function getLastSeenVersion(): number {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? Number(raw) || 0 : 0
  } catch {
    return 0
  }
}

export function setLastSeenVersion(version: number): void {
  try {
    localStorage.setItem(STORAGE_KEY, String(version))
  } catch {
    /* ignore */
  }
}

export function newAccountIds(
  registry: RegistryResponse,
  lastSeenVersion: number,
): Set<string> {
  if (!lastSeenVersion || registry.version <= lastSeenVersion) {
    return new Set()
  }
  // Without a prior snapshot we cannot know which accounts are new; mark none
  // until the user has opened the page once (version stored).
  return new Set()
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
