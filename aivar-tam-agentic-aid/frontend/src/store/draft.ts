import { create } from 'zustand'
import type { ReportType } from '../api/types'
import { lastQuarter } from '../lib/period'

interface DraftState {
  accountIds: string[]
  customerName: string
  reportType: ReportType
  useManagement: boolean
  periodStart: string
  periodEnd: string
  toggleAccount: (id: string, maxAccounts: number) => void
  setAccounts: (ids: string[]) => void
  setCustomerName: (name: string) => void
  setReportType: (t: ReportType) => void
  setUseManagement: (v: boolean) => void
  setPeriod: (start: string, end: string) => void
  reset: () => void
}

const initial = lastQuarter()

export const useDraft = create<DraftState>((set) => ({
  accountIds: [],
  customerName: '',
  reportType: 'sbr',
  useManagement: false,
  periodStart: initial.start,
  periodEnd: initial.end,
  toggleAccount: (id, maxAccounts) =>
    set((s) => {
      if (s.accountIds.includes(id)) {
        return { accountIds: s.accountIds.filter((a) => a !== id) }
      }
      if (s.accountIds.length >= maxAccounts) return s
      return { accountIds: [...s.accountIds, id] }
    }),
  setAccounts: (ids) => set({ accountIds: ids }),
  setCustomerName: (customerName) => set({ customerName }),
  setReportType: (reportType) => set({ reportType }),
  setUseManagement: (useManagement) => set({ useManagement }),
  setPeriod: (periodStart, periodEnd) => set({ periodStart, periodEnd }),
  reset: () => {
    const q = lastQuarter()
    set({
      accountIds: [],
      customerName: '',
      reportType: 'sbr',
      useManagement: false,
      periodStart: q.start,
      periodEnd: q.end,
    })
  },
}))
