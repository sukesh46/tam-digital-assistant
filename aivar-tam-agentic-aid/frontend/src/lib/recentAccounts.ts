const KEY = 'aivar-tam-recent-accounts'
const MAX_RECENT = 12

/** Account ids used in earlier reviews, most recent first. */
export function loadRecent(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || '[]')
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

/** Put these ids first (deduplicated, capped); returns the stored list. */
export function rememberRecent(ids: string[]): string[] {
  const next = [...new Set([...ids, ...loadRecent()])].slice(0, MAX_RECENT)
  try {
    localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    /* ignore */
  }
  return next
}
