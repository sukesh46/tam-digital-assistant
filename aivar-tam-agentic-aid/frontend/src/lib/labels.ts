import type { JobStep } from '../api/types'

const STAGE_LINES: Record<string, string> = {
  queued: 'Waiting to start',
  assume_roles: 'Checking access',
  collect_cost: 'Collecting data',
  collect_opt_ta: 'Collecting data',
  collect_support: 'Collecting data',
  collect_inv_sec: 'Collecting data',
  normalise: 'Preparing your data',
  build: 'Writing the deck',
  publish: 'Publishing your file',
  done: 'Finishing up',
}

/**
 * One plain status line for the run page, from the job's stage (or, when the
 * stage is missing, the running step). `collectionDone` moves a lingering
 * collection stage on to the next phase.
 */
export function pipelineStatusLine(
  stage: string | undefined,
  steps: Pick<JobStep, 'key' | 'state'>[] | undefined,
  collectionDone = false,
): string {
  const key = stage || steps?.find((s) => s.state === 'running')?.key
  if (!key) return 'Starting'
  if (collectionDone && key.startsWith('collect_')) return STAGE_LINES.normalise!
  return STAGE_LINES[key] ?? 'Working'
}
