import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getJob } from '../api/client'
import { DEFAULT_STEPS, type Job } from '../api/types'
import { ActivityFeed } from '../components/ActivityFeed'
import { KpiTile } from '../components/KpiTile'
import { ProgressBar } from '../components/ProgressBar'
import { StatusChip } from '../components/StatusChip'
import { Stepper } from '../components/Stepper'
import { formatElapsed } from '../lib/format'
import {
  friendlyStageDetail,
  friendlyStageTitle,
} from '../lib/labels'
import { updatePastJobStatus } from '../lib/localJobs'

function sourcesDone(job: Job | undefined): string {
  const sources = job?.sources || {}
  const keys = Object.keys(sources)
  if (!keys.length) return '0/7'
  const ok = keys.filter((k) => sources[k]?.status === 'ok').length
  return `${ok}/7`
}

function isTerminal(status: string | undefined): boolean {
  return status === 'succeeded' || status === 'failed'
}

export function LiveRunPage() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const [hidden, setHidden] = useState(document.hidden)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const onVis = () => setHidden(document.hidden)
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

  const startedAt = useMemo(() => Date.now(), [jobId])

  const query = useQuery({
    queryKey: ['job', jobId],
    enabled: Boolean(jobId) && !hidden,
    queryFn: ({ signal }) => getJob(jobId!, signal),
    refetchInterval: (q) => {
      const status = q.state.data?.status
      if (isTerminal(status)) return false
      const age = Date.now() - startedAt
      return age > 120_000 ? 5_000 : 2_000
    },
    retry: 2,
  })

  const job = query.data
  const terminal = isTerminal(job?.status)

  useEffect(() => {
    if (terminal) return
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [terminal])

  const steps =
    job?.steps && job.steps.length > 0 ? job.steps : DEFAULT_STEPS

  useEffect(() => {
    if (!job?.status) return
    updatePastJobStatus(job.job_id || jobId || '', String(job.status))
  }, [job?.status, job?.job_id, jobId])

  // Auto-open Results shortly after success (do not gate on state that
  // re-triggers cleanup and cancels the timer).
  useEffect(() => {
    if (job?.status !== 'succeeded' || !jobId) return
    const t = window.setTimeout(() => {
      navigate(`/results/${jobId}`)
    }, 1500)
    return () => window.clearTimeout(t)
  }, [job?.status, jobId, navigate])

  const elapsedMs = useMemo(() => {
    const startMs = job?.created_at
      ? new Date(job.created_at).getTime()
      : startedAt
    if (terminal) {
      const endMs = job?.heartbeat_at
        ? new Date(job.heartbeat_at).getTime()
        : startMs
      return Math.max(0, endMs - startMs)
    }
    return Math.max(0, now - startMs)
  }, [job?.created_at, job?.heartbeat_at, terminal, now, startedAt])

  if (!jobId) {
    return (
      <div className="space-y-3">
        <h2 className="text-[22px] font-semibold text-ink">Live Run</h2>
        <p className="text-sm text-muted">
          No active review. Start one from{' '}
          <Link className="text-blue-4 underline" to="/">
            New Review
          </Link>
          .
        </p>
      </div>
    )
  }

  const stageTitle = terminal
    ? job?.status === 'succeeded'
      ? 'Complete'
      : 'Failed'
    : friendlyStageTitle(job?.stage)
  const stageDetail = terminal
    ? job?.status === 'succeeded'
      ? 'Opening results…'
      : job?.error || 'Review failed'
    : friendlyStageDetail(job?.stage, steps)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold text-ink">Live Run</h2>
          <p className="mt-1 text-sm text-muted">
            {job?.customer_name || 'Review in progress'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {query.isError ? (
            <StatusChip label="Reconnecting…" tone="amber" dot />
          ) : null}
          {job?.status === 'succeeded' ? (
            <StatusChip label="Complete — opening results" tone="green" dot />
          ) : null}
          {job?.status === 'failed' ? (
            <StatusChip label="Failed" tone="red" dot />
          ) : null}
          {job?.status === 'stalled' ? (
            <StatusChip label="Stalled" tone="amber" dot />
          ) : null}
          {job?.status === 'succeeded' ? (
            <Link
              to={`/results/${jobId}`}
              className="rounded-[14px] bg-blue-4 px-3 py-1.5 text-sm font-semibold text-white"
            >
              View results
            </Link>
          ) : null}
        </div>
      </div>

      {job?.status === 'stalled' ? (
        <div
          className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-chip-amber bg-[#FFF6E5] px-4 py-3"
          role="alert"
        >
          <p className="text-sm text-ink">
            This run has not reported progress for 3 minutes.
          </p>
          <button
            type="button"
            onClick={() => query.refetch()}
            className="rounded-[14px] border border-hairline bg-white px-3 py-1.5 text-sm font-medium"
          >
            Refresh
          </button>
        </div>
      ) : null}

      {job?.status === 'failed' && job.error ? (
        <div className="rounded-[14px] border border-chip-red-text/30 bg-chip-red-bg px-4 py-3 text-sm text-chip-red-text">
          {job.error}
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile
          label="Accounts done"
          value={(() => {
            const total = job?.account_ids?.length || 0
            const doneMap = job?.accounts_done
            const done =
              typeof doneMap === 'object' && doneMap
                ? Object.keys(doneMap).length
                : typeof doneMap === 'number'
                  ? doneMap
                  : 0
            return `${done}/${total || '—'}`
          })()}
          ring={(() => {
            const total = job?.account_ids?.length || 0
            if (!total) return 0
            const doneMap = job?.accounts_done
            const done =
              typeof doneMap === 'object' && doneMap
                ? Object.keys(doneMap).length
                : 0
            return done / total
          })()}
          highlight={!terminal}
        />
        <KpiTile label="Sources ok" value={sourcesDone(job)} ring={(() => {
          const [ok, total] = sourcesDone(job).split('/').map(Number)
          return total ? (ok || 0) / total : 0
        })()} />
        <KpiTile label="Elapsed" value={formatElapsed(elapsedMs)} />
        <KpiTile label="Stage" value={stageTitle} hint={stageDetail} highlight />
      </div>

      <ProgressBar steps={steps} />

      <div className="grid gap-6 lg:grid-cols-2">
        <section>
          <h3 className="mb-3 text-sm font-semibold text-ink">Steps</h3>
          <Stepper steps={steps} />
        </section>
        <section>
          <h3 className="mb-3 text-sm font-semibold text-ink">Activity log</h3>
          <div className="overflow-hidden rounded-[14px] border border-hairline">
            <table className="w-full text-left text-sm">
              <thead className="bg-tile-bg text-xs uppercase text-muted">
                <tr>
                  <th className="px-3 py-2 font-semibold">Time</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                  <th className="px-3 py-2 font-semibold">Message</th>
                </tr>
              </thead>
              <tbody>
                {(job?.events || []).slice(-12).map((ev, i) => (
                  <tr key={`${ev.t}-${i}`} className="border-t border-hairline">
                    <td className="px-3 py-2 font-mono text-xs text-muted">
                      {String(ev.t).slice(11, 19) || '—'}
                    </td>
                    <td className="px-3 py-2">
                      <StatusChip
                        label={ev.level || 'info'}
                        tone={
                          ev.level === 'error'
                            ? 'red'
                            : ev.level === 'warn'
                              ? 'amber'
                              : 'blue'
                        }
                      />
                    </td>
                    <td className="px-3 py-2 text-ink">{ev.msg}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!job?.events?.length ? (
              <p className="px-3 py-4 text-sm text-muted">Waiting for events…</p>
            ) : null}
          </div>
          <div className="sr-only">
            <ActivityFeed events={job?.events} />
          </div>
        </section>
      </div>

      {job?.accounts_done && typeof job.accounts_done === 'object' ? (
        <section>
          <h3 className="mb-3 text-sm font-semibold text-ink">Per-account progress</h3>
          <ul className="max-h-48 overflow-auto rounded-[14px] border border-hairline">
            {Object.entries(job.accounts_done).map(([id, st]) => (
              <li
                key={id}
                className="flex items-center justify-between border-t border-hairline px-3 py-2 first:border-t-0"
              >
                <span className="font-mono text-xs">{id}</span>
                <StatusChip
                  label={String(st)}
                  tone={st === 'ok' ? 'green' : st === 'failed' ? 'red' : 'amber'}
                />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}
