import type { ReactNode } from 'react'

export function KpiTile({
  label,
  value,
  hint,
}: {
  label: string
  value: string
  hint?: ReactNode
}) {
  return (
    <div className="rounded-[14px] border border-hairline bg-tile-bg px-4 py-3">
      <div className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
        {label}
      </div>
      <div className="mt-1 tabular text-[36px] font-bold leading-none text-ink">
        {value}
      </div>
      {hint ? <div className="mt-2 text-xs text-muted">{hint}</div> : null}
    </div>
  )
}
