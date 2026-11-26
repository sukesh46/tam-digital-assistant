/** Default period = last full calendar quarter (month-aligned exclusive end). */

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

export function isoMonthStart(year: number, month: number): string {
  return `${year}-${pad(month)}-01`
}

export function lastQuarter(): { start: string; end: string } {
  const now = new Date()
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

export function monthInputValue(isoDate: string): string {
  return isoDate.slice(0, 7)
}

export function monthInputToStart(value: string): string {
  if (!/^\d{4}-\d{2}$/.test(value)) throw new Error('Invalid month')
  return `${value}-01`
}

/** Exclusive end = first day of the month after the selected end month. */
export function monthInputToExclusiveEnd(value: string): string {
  if (!/^\d{4}-\d{2}$/.test(value)) throw new Error('Invalid month')
  const [ys, ms] = value.split('-')
  let y = Number(ys)
  let m = Number(ms) + 1
  if (m > 12) {
    m = 1
    y += 1
  }
  return isoMonthStart(y, m)
}

export function exclusiveEndToMonthInput(isoEnd: string): string {
  const d = new Date(`${isoEnd}T00:00:00Z`)
  d.setUTCMonth(d.getUTCMonth() - 1)
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}`
}
