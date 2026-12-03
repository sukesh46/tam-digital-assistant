import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  getRequestedBy,
  initialsFromName,
  setRequestedBy,
} from '../lib/requestedBy'

const TABS = [
  { to: '/', label: 'New review', end: true },
  { to: '/run', label: 'Runs' },
  { to: '/results', label: 'Results' },
]

export function AppShell() {
  const [name, setName] = useState(() => getRequestedBy() || 'TAM')

  useEffect(() => {
    if (!getRequestedBy()) setRequestedBy('TAM')
  }, [])

  const initials = initialsFromName(name)

  return (
    <div className="min-h-screen bg-page-bg lg:flex">
      <aside
        className="flex w-full flex-row items-center gap-2 border-b border-hairline bg-white px-3 py-3 lg:w-56 lg:flex-col lg:items-stretch lg:border-b-0 lg:border-r lg:px-4 lg:py-6"
        aria-label="Primary"
      >
        <div className="hidden text-[13px] font-semibold tracking-tight text-navy-900 lg:block">
          Aivar × TAM
        </div>
        <nav className="flex flex-1 gap-1 lg:mt-6 lg:flex-col">
          {TABS.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                `rounded-full px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? 'bg-navy-900 text-white'
                    : 'text-muted hover:bg-navy-50 hover:text-navy-900'
                }`
              }
            >
              {tab.label}
            </NavLink>
          ))}
        </nav>
        <label className="mt-auto flex items-center gap-2 rounded-[14px] border border-hairline px-2 py-1.5">
          <span
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy-900 text-[11px] font-bold text-white"
            aria-hidden
          >
            {initials}
          </span>
          <input
            value={name}
            onChange={(e) => {
              const v = e.target.value.slice(0, 60)
              setName(v)
              setRequestedBy(v)
            }}
            className="min-w-0 flex-1 border-0 bg-transparent text-xs font-semibold text-ink outline-none"
            aria-label="Requested by"
            title="Sent as requested_by on each job"
          />
        </label>
      </aside>

      <div className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
        <div className="mx-auto w-full max-w-[1120px]">
          <header className="mb-6 rounded-[18px] bg-navy-900 px-5 py-4 text-white shadow-[0_12px_40px_rgba(15,31,56,0.25)]">
            <h1 className="text-[18px] font-semibold tracking-tight">
              Aivar × TAM — Agentic Aid
            </h1>
            <p className="mt-1 text-sm text-navy-100">
              Generate Strategic or Quarterly Business Reviews for your customers.
            </p>
          </header>
          <main className="rounded-[22px] bg-card p-5 shadow-[0_20px_60px_rgba(0,0,0,0.06)] sm:p-7">
            <Outlet />
          </main>
        </div>
      </div>
    </div>
  )
}
