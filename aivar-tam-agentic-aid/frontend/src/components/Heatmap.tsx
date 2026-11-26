import type { Job, SourceInfo } from '../api/types'
import { SOURCE_LABELS, SOURCE_ORDER } from '../api/types'

function cellStyle(status: string | undefined): {
  className: string
  label: string
} {
  switch (status) {
    case 'ok':
      return { className: 'bg-blue-4 text-white', label: 'Collected' }
    case 'partial':
      return { className: 'bg-blue-3 text-white', label: 'Partial' }
    case 'insufficient':
      return {
        className: 'bg-blue-1 text-muted ring-1 ring-inset ring-chip-amber',
        label: 'Not available',
      }
    case 'denied':
      return {
        className: 'bg-blue-1 text-muted ring-1 ring-inset ring-chip-amber',
        label: 'Denied',
      }
    case 'error':
      return {
        className: 'bg-blue-1 text-muted ring-1 ring-inset ring-chip-red-text',
        label: 'Error',
      }
    default:
      return { className: 'bg-blue-1 text-muted', label: 'Unknown' }
  }
}

function statusForCell(
  source: SourceInfo | undefined,
  accountId: string,
): string {
  if (!source) return 'insufficient'
  const per = source.per_account?.[accountId]
  if (per) return per
  return String(source.status || 'insufficient')
}

export function Heatmap({ job }: { job: Job }) {
  const accounts = job.account_ids || []
  const sources = job.sources || {}

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 className="text-[22px] font-semibold text-ink">Data coverage</h3>
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <span className="inline-flex items-center gap-1">
            <i className="inline-block h-3 w-6 rounded bg-blue-1 ring-1 ring-chip-amber" /> Not available
          </span>
          <span className="inline-flex items-center gap-1">
            <i className="inline-block h-3 w-6 rounded bg-blue-3" /> Partial
          </span>
          <span className="inline-flex items-center gap-1">
            <i className="inline-block h-3 w-6 rounded bg-blue-4" /> Collected
          </span>
        </div>
      </div>
      <div className="overflow-x-auto rounded-[14px] border border-hairline">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-tile-bg text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
            <tr>
              <th className="px-3 py-2">Source</th>
              {accounts.map((a) => (
                <th key={a} className="px-3 py-2 font-mono normal-case tracking-normal">
                  {a}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {SOURCE_ORDER.map((key) => (
              <tr key={key} className="border-t border-hairline">
                <td className="px-3 py-2 font-medium text-ink">
                  {SOURCE_LABELS[key] || key}
                </td>
                {accounts.map((a) => {
                  const st = statusForCell(sources[key], a)
                  const style = cellStyle(st)
                  return (
                    <td key={a} className="px-3 py-2">
                      <div
                        className={`flex h-9 items-center justify-center rounded-[8px] text-[11px] font-semibold ${style.className}`}
                        title={sources[key]?.reason || style.label}
                      >
                        {style.label}
                      </div>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
