export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function formatClock(iso: string): string {
  try {
    const d = new Date(iso)
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  } catch {
    return ''
  }
}

export function shortModelName(modelId: string): string {
  if (!modelId) return '—'
  const last = modelId.split('/').pop() || modelId
  return last.replace(/^apac\./, '').replace(/-v\d+:\d+$/, '')
}

export function fileNameFromKey(key?: string): string {
  if (!key) return 'QBR.pptx'
  return key.split('/').pop() || 'QBR.pptx'
}

/** `1 account`, `2 accounts`. */
export function pluralize(n: number, singular: string, plural = `${singular}s`): string {
  return `${n} ${n === 1 ? singular : plural}`
}

/** Medium local date for an ISO timestamp; falls back to the raw text if unparseable. */
export function formatDate(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString([], { dateStyle: 'medium' })
}
