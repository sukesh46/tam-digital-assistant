import type { JobStep, StepState } from '../api/types'

function segClass(state: StepState | undefined): string {
  switch (state) {
    case 'done':
      return 'bg-blue-4'
    case 'running':
      return 'bg-blue-3 animate-pulse-soft'
    case 'warn':
      return 'bg-chip-amber'
    case 'failed':
      return 'bg-chip-red-text'
    default:
      return 'bg-blue-1'
  }
}

export function ProgressBar({ steps }: { steps: JobStep[] }) {
  const list = steps.length ? steps : Array.from({ length: 8 }, () => undefined)
  return (
    <div
      className="flex h-3 gap-1"
      role="progressbar"
      aria-label="Review progress"
      aria-valuemin={0}
      aria-valuemax={list.length}
      aria-valuenow={list.filter((s) => s?.state === 'done').length}
    >
      {list.map((step, i) => (
        <div
          key={step?.key || i}
          className={`flex-1 rounded-[6px] ${segClass(step?.state)}`}
          title={step ? `${step.label}: ${step.state}` : 'pending'}
        />
      ))}
    </div>
  )
}

export function MiniBlocks({ state }: { state: StepState }) {
  const filled =
    state === 'done' ? 5 : state === 'running' ? 3 : state === 'warn' || state === 'failed' ? 2 : 0
  return (
    <div className="flex gap-0.5" aria-hidden>
      {Array.from({ length: 5 }, (_, i) => (
        <span
          key={i}
          className={`h-2 w-2 rounded-[2px] ${
            i < filled
              ? state === 'failed'
                ? 'bg-chip-red-text'
                : state === 'warn'
                  ? 'bg-chip-amber'
                  : state === 'running'
                    ? 'bg-blue-3'
                    : 'bg-blue-4'
              : 'bg-blue-1'
          }`}
        />
      ))}
    </div>
  )
}
