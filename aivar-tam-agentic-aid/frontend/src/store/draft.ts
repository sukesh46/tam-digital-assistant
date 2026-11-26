import { create } from 'zustand'
import { lastQuarter } from '../lib/period'

interface DraftState {
  accountIds: string[]
  customerName: string
  periodStart: string
  periodEnd: string
  toggleAccount: (id: string) => void
  setAccounts: (ids: string[]) => void
  setCustomerName: (name: string) => void
  setPeriod: (start: string, end: string) => void
  reset: () => void
}

const initial = lastQuarter()

export const useDraft = create<DraftState>((set) => ({
  accountIds: [],
  customerName: '',
  periodStart: initial.start,
  periodEnd: initial.end,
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
      accountIds: [],
      customerName: '',
      periodStart: q.start,
      periodEnd: q.end,
    })
  },
}))
