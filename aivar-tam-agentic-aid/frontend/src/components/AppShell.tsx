import { useState } from 'react'
import { Link, Outlet } from 'react-router-dom'
import { getRequestedBy, setRequestedBy } from '../lib/requestedBy'

export function AppShell() {
  // Empty until the user sets a name; nothing is stored on first load.
  const [name, setName] = useState(() => getRequestedBy())

  return (
    <div className="min-h-screen">
      <header className="glass sticky top-0 z-30 border-x-0 border-t-0">
        <div className="mx-auto flex h-14 w-full max-w-[880px] items-center justify-between gap-4 px-4 sm:px-6">
          <Link
            to="/"
            className="rounded text-[15px] font-semibold tracking-tight text-navy-900"
          >
            Aivar TAM
          </Link>
          <div className="flex min-w-0 items-center gap-4">
            <Link
              to="/results"
              className="rounded text-sm text-muted transition hover:text-navy-900"
            >
              Past reviews
            </Link>
            <input
              value={name}
              onChange={(e) => {
                const v = e.target.value.slice(0, 60)
                setName(v)
                setRequestedBy(v)
              }}
              placeholder="Your name"
              aria-label="Requested by"
              autoComplete="name"
              className="w-28 min-w-0 rounded-full border border-transparent bg-transparent px-3 py-1.5 text-sm text-navy-900 outline-none transition placeholder:text-muted hover:border-navy-900/10 focus:border-navy-900/20 focus:bg-white/70 sm:w-36"
            />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[720px] px-4 pb-20 pt-8 sm:px-6 sm:pt-14">
        <Outlet />
      </main>
    </div>
  )
}
