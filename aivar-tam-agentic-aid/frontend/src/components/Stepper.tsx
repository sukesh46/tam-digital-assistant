import type { JobStep } from '../api/types'
import { friendlyStepDetail } from '../lib/labels'
import { MiniBlocks } from './ProgressBar'
import { StatusChip } from './StatusChip'

function toneFor(state: JobStep['state']) {
  switch (state) {
    case 'done':
      return 'green' as const
    case 'running':
      return 'blue' as const
    case 'warn':
      return 'amber' as const
    case 'failed':
      return 'red' as const
    default:
      return 'grey' as const
  }
}

function labelFor(state: JobStep['state']) {
  switch (state) {
    case 'done':
      return 'Done'
    case 'running':
      return 'Running'
    case 'warn':
      return 'Limited'
    case 'failed':
      return 'Failed'
    default:
      return 'Pending'
  }
}

export function Stepper({ steps }: { steps: JobStep[] }) {
  return (
    <ul className="space-y-2">
      {steps.map((step) => (
        <li
          key={step.key}
          className="flex items-center justify-between gap-3 rounded-[14px] border border-hairline bg-white px-4 py-3"
        >
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="truncate text-sm font-semibold text-ink">{step.label}</p>
              <StatusChip label={labelFor(step.state)} tone={toneFor(step.state)} dot />
            </div>
            <p className="mt-0.5 truncate text-xs text-muted">
              {friendlyStepDetail(step.detail, step.state)}
            </p>
          </div>
          <MiniBlocks state={step.state} />
        </li>
      ))}
    </ul>
  )
}
