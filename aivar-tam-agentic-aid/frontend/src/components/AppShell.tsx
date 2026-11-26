import {
  Bell,
  Menu,
  Search,
  Settings,
} from 'lucide-react'
import { NavLink, Outlet } from 'react-router-dom'

const TABS = [
  { to: '/', label: 'New Review', end: true },
  { to: '/run', label: 'Live Run' },
  { to: '/results', label: 'Results' },
]

export function AppShell() {
  return (
    <div className="min-h-screen px-4 py-8 sm:px-6 lg:px-8">
      <div className="mx-auto w-full max-w-[1280px] rounded-[28px] bg-card p-6 shadow-[0_20px_60px_rgba(0,0,0,0.08)] sm:p-8">
        <header className="flex flex-wrap items-center gap-4 border-b border-hairline pb-4">
          <button
            type="button"
            className="rounded-[8px] p-2 text-muted hover:bg-tile-bg"
            aria-label="Menu"
          >
            <Menu size={18} />
          </button>
          <h1 className="text-[20px] font-semibold text-ink">
            Aivar x TAM - Agentic Aid
          </h1>

          <nav
            className="mx-auto flex items-center gap-1 rounded-full bg-tile-bg p-1"
            aria-label="Primary"
          >
            {TABS.map((tab) => (
              <NavLink
                key={tab.to}
                to={tab.to}
                end={tab.end}
                className={({ isActive }) =>
                  `rounded-full px-4 py-1.5 text-sm font-medium transition ${
                    isActive
                      ? 'bg-white text-ink shadow-sm'
                      : 'text-muted hover:text-ink'
                  }`
                }
              >
                {tab.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-1">
            <button
              type="button"
              className="rounded-[8px] p-2 text-muted hover:bg-tile-bg"
              aria-label="Search"
            >
              <Search size={18} />
            </button>
            <button
              type="button"
              className="rounded-[8px] p-2 text-muted hover:bg-tile-bg"
              aria-label="Notifications"
            >
              <Bell size={18} />
            </button>
            <div className="mx-1 flex items-center gap-2 rounded-[14px] border border-hairline px-2 py-1">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-1 text-[11px] font-bold text-blue-4">
                TAM
              </span>
              <div className="leading-tight">
                <div className="text-xs font-semibold text-ink">TAM</div>
                <div className="text-[10px] text-muted">Test mode</div>
              </div>
            </div>
            <button
              type="button"
              className="rounded-[8px] p-2 text-muted hover:bg-tile-bg"
              aria-label="Settings"
            >
              <Settings size={18} />
            </button>
          </div>
        </header>

        <main className="pt-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
