import type { ReactNode } from 'react'

export function KpiTile({
  label,
  value,
  hint,
  ring,
  highlight,
}: {
  label: string
  value: string
  hint?: ReactNode
  /** 0–1 progress for ring gauge */
  ring?: number
  highlight?: boolean
}) {
  const pct = Math.max(0, Math.min(1, ring ?? -1))
  const showRing = ring !== undefined && ring >= 0
  const r = 18
  const c = 2 * Math.PI * r
  const offset = c * (1 - pct)

  return (
    <div
      className={`rounded-[14px] border px-4 py-3 ${
        highlight
          ? 'border-navy-900 bg-navy-900 text-white'
          : 'border-hairline bg-tile-bg text-ink'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div
          className={`text-[11px] font-semibold uppercase tracking-[0.06em] ${
            highlight ? 'text-navy-100' : 'text-muted'
          }`}
        >
          {label}
        </div>
        {showRing ? (
          <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden>
            <circle
              cx="22"
              cy="22"
              r={r}
              fill="none"
              className={highlight ? 'stroke-navy-500' : 'stroke-hairline'}
              strokeWidth="4"
            />
            <circle
              cx="22"
              cy="22"
              r={r}
              fill="none"
              className={highlight ? 'stroke-white' : 'stroke-navy-900'}
              strokeWidth="4"
              strokeDasharray={c}
              strokeDashoffset={offset}
              strokeLinecap="round"
              transform="rotate(-90 22 22)"
            />
          </svg>
        ) : null}
      </div>
      <div
        className={`mt-1 tabular text-[36px] font-bold leading-none ${
          highlight ? 'text-white' : 'text-ink'
        }`}
      >
        {value}
      </div>
      {hint ? (
        <div className={`mt-2 text-xs ${highlight ? 'text-navy-100' : 'text-muted'}`}>
          {hint}
        </div>
      ) : null}
    </div>
  )
}
