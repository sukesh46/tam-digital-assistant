export function fileNameFromKey(key?: string): string {
  if (!key) return 'QBR.pptx'
  return key.split('/').pop() || 'QBR.pptx'
}

/** `1 account`, `2 accounts`. */
export function pluralize(n: number, singular: string, plural = `${singular}s`): string {
  return `${n} ${n === 1 ? singular : plural}`
}
