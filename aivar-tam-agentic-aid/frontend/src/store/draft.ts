import { create } from 'zustand'
import type { ReportType } from '../api/types'
import { lastQuarter } from '../lib/period'

interface DraftState {
  accountIds: string[]
  /** Name typed by the user; ignored until `customerNameTouched`. */
  customerName: string
  customerNameTouched: boolean
  reportType: ReportType
  useManagement: boolean
  periodStart: string
  periodEnd: string
  /** Transient message for the New Review page (cleared on dismiss/leave). */
  notice: string
  setNotice: (notice: string) => void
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
  customerNameTouched: false,
  reportType: 'sbr',
  useManagement: false,
  periodStart: initial.start,
  periodEnd: initial.end,
  notice: '',
  setNotice: (notice) => set({ notice }),
  toggleAccount: (id, maxAccounts) =>
    set((s) => {
      if (s.accountIds.includes(id)) {
        return { accountIds: s.accountIds.filter((a) => a !== id) }
      }
      if (s.accountIds.length >= maxAccounts) return s
      return { accountIds: [...s.accountIds, id] }
    }),
  setAccounts: (ids) => set({ accountIds: ids }),
  setCustomerName: (customerName) => set({ customerName, customerNameTouched: true }),
  setReportType: (reportType) => set({ reportType }),
  setUseManagement: (useManagement) => set({ useManagement }),
  setPeriod: (periodStart, periodEnd) => set({ periodStart, periodEnd }),
  reset: () => {
    const q = lastQuarter()
    set({
      accountIds: [],
      customerName: '',
      customerNameTouched: false,
      reportType: 'sbr',
      useManagement: false,
      periodStart: q.start,
      periodEnd: q.end,
      notice: '',
    })
  },
}))
