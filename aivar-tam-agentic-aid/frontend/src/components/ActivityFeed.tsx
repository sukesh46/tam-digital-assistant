import { Activity, AlertTriangle, Info } from 'lucide-react'
import type { JobEvent } from '../api/types'
import { formatClock } from '../lib/format'
import { friendlyEventMessage } from '../lib/labels'

export function ActivityFeed({ events }: { events: JobEvent[] | undefined }) {
  if (!events || events.length === 0) {
    return (
      <ul className="space-y-2" aria-busy="true" aria-label="Waiting for activity">
        {Array.from({ length: 4 }, (_, i) => (
          <li key={i} className="shimmer h-12 rounded-[14px]" />
        ))}
      </ul>
    )
  }

  const newestFirst = [...events].reverse()

  return (
    <ul className="max-h-[420px] space-y-2 overflow-y-auto" aria-live="polite">
      {newestFirst.map((ev, i) => {
        const Icon =
          ev.level === 'error' || ev.level === 'warn' ? AlertTriangle : Info
        return (
          <li
            key={`${ev.t}-${i}`}
            className="flex items-start gap-3 rounded-[14px] border border-hairline bg-white px-3 py-2.5"
          >
            <span className="mt-0.5 rounded-[8px] bg-tile-bg p-1.5 text-blue-4">
              {i === 0 ? <Activity size={14} /> : <Icon size={14} />}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-sm text-ink">{friendlyEventMessage(ev.msg)}</p>
              <p className="text-[11px] text-muted">{formatClock(ev.t)}</p>
            </div>
          </li>
        )
      })}
    </ul>
  )
}
