import type { Job } from '../api/types'
import { sourceCounts, sourceCountsSummary } from '../lib/progress'

const PARTS = [
  { key: 'ok', label: 'collected', stroke: 'stroke-chip-green-text', dot: 'bg-chip-green-text' },
  { key: 'partial', label: 'partial', stroke: 'stroke-blue-3', dot: 'bg-blue-3' },
  { key: 'insufficient', label: 'limited', stroke: 'stroke-chip-amber', dot: 'bg-chip-amber' },
  { key: 'error', label: 'error', stroke: 'stroke-chip-red-text', dot: 'bg-chip-red-text' },
  { key: 'other', label: 'other', stroke: 'stroke-blue-2', dot: 'bg-blue-2' },
] as const

/** Source status doughnut with a text alternative (aria-label + the visible legend). */
export function SourceDoughnut({ sources }: { sources: Job['sources'] }) {
  const counts = sourceCounts(sources)
  const total = Math.max(1, PARTS.reduce((n, p) => n + counts[p.key], 0))
  const r = 15.915
  const circ = 2 * Math.PI * r
  const present = PARTS.filter((p) => counts[p.key] > 0)
  const slices = present.map((p, i) => {
    const dash = (counts[p.key] / total) * circ
    const before = present
      .slice(0, i)
      .reduce((n, q) => n + (counts[q.key] / total) * circ, 0)
    return { ...p, dash, offset: -before }
  })
  return (
    <div className="flex items-center gap-4 rounded-[14px] border border-hairline p-4">
      <svg
        width="96"
        height="96"
        viewBox="0 0 42 42"
        role="img"
        aria-label={sourceCountsSummary(counts)}
      >
        {slices.map((s) => (
          <circle
            key={s.key}
            cx="21"
            cy="21"
            r={r}
            fill="transparent"
            className={s.stroke}
            strokeWidth="6"
            strokeDasharray={`${s.dash} ${circ - s.dash}`}
            strokeDashoffset={s.offset}
          />
        ))}
      </svg>
      <ul className="space-y-1 text-xs">
        {PARTS.map((p) => (
          <li key={p.key} className="flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${p.dot}`} aria-hidden />
            {p.label}: {counts[p.key]}
          </li>
        ))}
      </ul>
    </div>
  )
}
