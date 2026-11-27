import { create } from 'zustand'
import { lastQuarter } from '../lib/period'

interface DraftState {
  customerId: string
  customerName: string
  /** Empty string = Mode 2 (none). */
  managementId: string
  accountIds: string[]
  periodStart: string
  periodEnd: string
  selectCustomer: (id: string, name: string) => void
  setManagementId: (id: string) => void
  toggleAccount: (id: string) => void
  setAccounts: (ids: string[]) => void
  setCustomerName: (name: string) => void
  setPeriod: (start: string, end: string) => void
  reset: () => void
}

const initial = lastQuarter()

export const useDraft = create<DraftState>((set) => ({
  customerId: '',
  customerName: '',
  managementId: '',
  accountIds: [],
  periodStart: initial.start,
  periodEnd: initial.end,
  selectCustomer: (customerId, customerName) =>
    set({
      customerId,
      customerName,
      managementId: '',
      accountIds: [],
    }),
  setManagementId: (managementId) => set({ managementId }),
  toggleAccount: (id) =>
    set((s) => {
      if (s.accountIds.includes(id)) {
        return { accountIds: s.accountIds.filter((a) => a !== id) }
      }
      if (s.accountIds.length >= 20) return s
      return { accountIds: [...s.accountIds, id] }
    }),
  setAccounts: (ids) => set({ accountIds: ids.slice(0, 20) }),
  setCustomerName: (customerName) => set({ customerName }),
  setPeriod: (periodStart, periodEnd) => set({ periodStart, periodEnd }),
  reset: () => {
    const q = lastQuarter()
    set({
      customerId: '',
      customerName: '',
      managementId: '',
      accountIds: [],
      periodStart: q.start,
      periodEnd: q.end,
    })
  },
}))
