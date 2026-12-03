/** Default period = last full calendar quarter (month-aligned exclusive end). */

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

export function isoMonthStart(year: number, month: number): string {
  return `${year}-${pad(month)}-01`
}

export function lastQuarter(now: Date = new Date()): { start: string; end: string } {
  const y = now.getUTCFullYear()
  const m = now.getUTCMonth() + 1 // 1-12
  const q = Math.floor((m - 1) / 3) // 0-3 current quarter index
  let startY = y
  let startQ = q - 1
  if (startQ < 0) {
    startQ = 3
    startY = y - 1
  }
  const startMonth = startQ * 3 + 1
  const endMonth = startMonth + 3
  const endY = endMonth > 12 ? startY + 1 : startY
  const endM = endMonth > 12 ? endMonth - 12 : endMonth
  return {
    start: isoMonthStart(startY, startMonth),
    end: isoMonthStart(endY, endM),
  }
}

const MONTH_RE = /^(\d{4})-(0[1-9]|1[0-2])$/
const ISO_DATE_RE = /^(\d{4})-(0[1-9]|1[0-2])-\d{2}$/

/** `YYYY-MM` for a month input, or '' when the stored date is empty/invalid. */
export function monthInputValue(isoDate: string): string {
  return ISO_DATE_RE.test(isoDate) ? isoDate.slice(0, 7) : ''
}

/** First day of the chosen month, or null when the input is cleared/invalid. */
export function monthInputToStart(value: string): string | null {
  return MONTH_RE.test(value) ? `${value}-01` : null
}

/** Exclusive end = first day of the month after the selected end month; null if invalid. */
export function monthInputToExclusiveEnd(value: string): string | null {
  const m = MONTH_RE.exec(value)
  if (!m) return null
  const y = Number(m[1])
  const mo = Number(m[2])
  return mo === 12 ? isoMonthStart(y + 1, 1) : isoMonthStart(y, mo + 1)
}

/** Month input value (the last included month) for an exclusive end date. */
export function exclusiveEndToMonthInput(isoEnd: string): string {
  const m = ISO_DATE_RE.exec(isoEnd)
  if (!m) return ''
  const y = Number(m[1])
  const mo = Number(m[2])
  return mo === 1 ? `${y - 1}-12` : `${y}-${pad(mo - 1)}`
}

export function isValidPeriod(start: string, end: string): boolean {
  return ISO_DATE_RE.test(start) && ISO_DATE_RE.test(end) && start < end
}
