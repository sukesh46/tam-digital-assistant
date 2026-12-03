import { isValidPeriod } from './period'
import { pluralize } from './format'

export const MAX_CUSTOMER_NAME = 80

export interface GenerateInput {
  accountCount: number
  maxAccounts: number
  customerName: string
  periodStart: string
  periodEnd: string
}

/** First reason Generate must stay disabled, or null when the form is valid. */
export function generateBlocker(i: GenerateInput): string | null {
  if (i.accountCount === 0) return 'Select at least one account.'
  if (i.accountCount > i.maxAccounts) {
    return `Selection is above the limit of ${pluralize(i.maxAccounts, 'account')}. Remove some to continue.`
  }
  const name = i.customerName.trim()
  if (!name) return 'Enter a customer name for the deck.'
  if (name.length > MAX_CUSTOMER_NAME) {
    return `Customer name must be ${MAX_CUSTOMER_NAME} characters or fewer.`
  }
  if (!isValidPeriod(i.periodStart, i.periodEnd)) {
    return 'Choose a valid review period (end month after start month).'
  }
  return null
}
