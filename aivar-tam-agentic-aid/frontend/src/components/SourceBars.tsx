import type { BarTone, SourceBar } from '../lib/sourceProgress'

const FILL: Record<BarTone, string> = {
  pending: 'bg-navy-900',
  ok: 'bg-navy-900',
  limited: 'bg-amber-fill',
  unavailable: 'bg-red-fill',
}

const NOTE: Partial<Record<BarTone, { word: string; cls: string }>> = {
  limited: { word: 'Limited', cls: 'text-amber-text' },
  unavailable: { word: 'Unavailable', cls: 'text-chip-red-text' },
}

/** Vertical stack of one progress bar per source; fill is the real finished share. */
export function SourceBars({ bars }: { bars: SourceBar[] }) {
  return (
    <ul className="space-y-5">
      {bars.map((bar) => {
        const pct = Math.round(bar.fraction * 100)
        const note = NOTE[bar.tone]
        const fraction =
          bar.total !== null && bar.total > 1 ? `${bar.done} of ${bar.total}` : null
        return (
          <li key={bar.key}>
            <div className="mb-2 flex items-baseline justify-between gap-3 text-sm">
              <span className="font-medium text-navy-900">{bar.label}</span>
              <span className="text-xs text-muted tabular">
                {note ? <span className={`font-medium ${note.cls}`}>{note.word}</span> : null}
                {note && fraction ? ' · ' : null}
                {fraction}
              </span>
            </div>
            <div
              role="progressbar"
              aria-label={bar.label}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={pct}
              className="h-1.5 overflow-hidden rounded-full bg-navy-900/10"
            >
              <div
                data-testid={`bar-${bar.key}`}
                className={`bar-fill h-full rounded-full transition-[width] duration-700 ease-out ${FILL[bar.tone]}`}
                style={{ width: `${bar.fraction * 100}%` }}
              />
            </div>
          </li>
        )
      })}
    </ul>
  )
}
