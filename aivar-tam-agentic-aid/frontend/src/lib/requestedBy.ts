const KEY = 'aivar-tam-requested-by'

const MAX_LENGTH = 60

/** Strip control characters, collapse whitespace, trim and cap the length. */
export function sanitiseRequestedBy(name: string): string {
  return (
    name
      // eslint-disable-next-line no-control-regex
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, MAX_LENGTH)
      .trim()
  )
}

/** Empty until the user sets a name; nothing is stored by default. */
export function getRequestedBy(): string {
  try {
    return sanitiseRequestedBy(localStorage.getItem(KEY) || '')
  } catch {
    return ''
  }
}

export function setRequestedBy(name: string): void {
  try {
    localStorage.setItem(KEY, sanitiseRequestedBy(name))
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
