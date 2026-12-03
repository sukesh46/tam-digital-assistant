const KEY = 'aivar-tam-requested-by'

export function getRequestedBy(): string {
  try {
    return localStorage.getItem(KEY) || ''
  } catch {
    return ''
  }
}

export function setRequestedBy(name: string): void {
  try {
    localStorage.setItem(KEY, name.slice(0, 60))
  } catch {
    /* ignore */
  }
}

export function initialsFromName(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (!parts.length) return '?'
  if (parts.length === 1) return parts[0]!.slice(0, 2).toUpperCase()
  return `${parts[0]![0] || ''}${parts[1]![0] || ''}`.toUpperCase()
}
