import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { getJob } from '../api/client'
import { SourceBars } from '../components/SourceBars'
import { pipelineStatusLine } from '../lib/labels'
import { updatePastJobStatus } from '../lib/localJobs'
import { collectionComplete, sourceBars } from '../lib/sourceProgress'

function isTerminal(status: string | undefined): boolean {
  return status === 'succeeded' || status === 'failed'
}

export function LiveRunPage() {
  const { jobId } = useParams()
  // Keyed so per-run state resets when the job changes.
  return <LiveRun key={jobId ?? ''} jobId={jobId} />
}

const ACTION =
  'inline-flex h-10 items-center rounded-full px-5 text-sm font-semibold transition'

function LiveRun({ jobId }: { jobId: string | undefined }) {
  const navigate = useNavigate()
  const [hidden, setHidden] = useState(document.hidden)
  const [startedAt] = useState(() => Date.now())

  useEffect(() => {
    const onVis = () => setHidden(document.hidden)
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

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

  if (!jobId) {
    return (
      <section className="glass rounded-[28px] p-8 text-center sm:p-12">
        <p className="text-navy-900">No review is running.</p>
        <Link
          to="/"
          className={`${ACTION} mt-5 bg-navy-900 text-white hover:bg-navy-700`}
        >
          New review
        </Link>
      </section>
    )
  }

  const bars = sourceBars(job)
  const collected = collectionComplete(bars)
  const status = String(job?.status ?? '')
  const failed = status === 'failed'
  const stalled = status === 'stalled'

  const headline =
    job?.customer_name ||
    (job?.report_type ? `${String(job.report_type).toUpperCase()} review` : 'Review')

  const statusLine = failed
    ? 'This review could not be completed.'
    : stalled
      ? 'This review has stopped reporting progress.'
      : status === 'succeeded'
        ? 'Opening your deck…'
        : query.isError
          ? 'Reconnecting…'
          : pipelineStatusLine(job?.stage, job?.steps, collected)
  const failure =
    failed && job?.error && job.error.length <= 140 ? job.error : null

  return (
    <section className="glass rounded-[28px] px-6 py-10 sm:px-12 sm:py-14">
      <div className="mx-auto max-w-[460px]">
        <h1 className="text-center text-[28px] font-semibold tracking-tight text-navy-900">
          {headline}
        </h1>
        <p
          className={`mt-2 text-center text-sm ${failed ? 'text-chip-red-text' : 'text-muted'}`}
          role={failed || stalled ? 'alert' : 'status'}
        >
          {statusLine}
          {failure ? <span className="block">{failure}</span> : null}
        </p>

        <div className="mt-10">
          <SourceBars bars={bars} />
        </div>

        {failed || stalled ? (
          <div className="mt-10 flex items-center justify-center gap-3">
            {stalled ? (
              <button
                type="button"
                onClick={() => query.refetch()}
                className={`${ACTION} bg-navy-900 text-white hover:bg-navy-700`}
              >
                Retry
              </button>
            ) : (
              <Link
                to="/"
                className={`${ACTION} bg-navy-900 text-white hover:bg-navy-700`}
              >
                Try again
              </Link>
            )}
            {stalled ? (
              <Link to="/" className={`${ACTION} text-navy-700 hover:bg-navy-900/10`}>
                Back
              </Link>
            ) : null}
          </div>
        ) : null}
      </div>
    </section>
  )
}
