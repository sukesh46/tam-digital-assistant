import { useMutation, useQueries, useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getDownloadUrl, getJob } from '../api/client'
import type { Job } from '../api/types'
import { fileNameFromKey } from '../lib/format'
import { loadPastJobs } from '../lib/localJobs'
import { PROGRESS_LABELS } from '../lib/sourceProgress'
import { SOURCE_ORDER } from '../api/types'

type DlState = 'idle' | 'preparing' | 'ready' | 'expired'

function sourceWord(status: string): string {
  switch (status) {
    case 'ok':
      return 'Collected'
    case 'partial':
      return 'Partial'
    case 'insufficient':
      return 'Limited data'
    case 'denied':
    case 'error':
      return 'Unavailable'
    default:
      return 'Not collected'
  }
}

function limitedData(job: Job): boolean {
  if (job.result?.insufficient_sections?.length) return true
  return Object.values(job.sources || {}).some((s) => s.status !== 'ok')
}

const PRIMARY =
  'inline-flex items-center justify-center rounded-full bg-navy-900 font-semibold text-white transition hover:bg-navy-700 disabled:cursor-not-allowed disabled:opacity-40'
const QUIET = 'rounded text-sm text-navy-700 underline-offset-4 hover:underline'

export function ResultsPage() {
  const { jobId } = useParams()
  const [dlState, setDlState] = useState<DlState>('idle')
  const [dlError, setDlError] = useState('')

  const jobQuery = useQuery({
    queryKey: ['job', jobId],
    enabled: Boolean(jobId),
    queryFn: ({ signal }) => getJob(jobId!, signal),
  })

  // Past runs are written by New Review / Live Run before this page mounts.
  const [past] = useState(loadPastJobs)
  const pastQueries = useQueries({
    queries: past.slice(0, 8).map((p) => ({
      queryKey: ['job', p.job_id],
      queryFn: ({ signal }: { signal?: AbortSignal }) => getJob(p.job_id, signal),
      enabled: !jobId,
      staleTime: 60_000,
      retry: false,
    })),
  })

  const download = useMutation({
    mutationFn: async () => {
      setDlState('preparing')
      setDlError('')
      const { url } = await getDownloadUrl(jobId!)
      setDlState('ready')
      const a = document.createElement('a')
      a.href = url
      a.rel = 'noopener'
      a.download = fileNameFromKey(jobQuery.data?.result?.s3_key)
      document.body.appendChild(a)
      a.click()
      a.remove()
      window.setTimeout(() => setDlState('expired'), 14 * 60 * 1000)
    },
    onError: (err: Error) => {
      setDlState('idle')
      setDlError(err.message)
    },
  })

  if (!jobId) {
    return (
      <section className="glass rounded-[28px] p-6 sm:p-9">
        <h1 className="text-[28px] font-semibold tracking-tight text-navy-900">
          Past reviews
        </h1>
        {past.length ? (
          <PastRuns past={past} pastQueries={pastQueries} />
        ) : (
          <p className="mt-4 text-sm text-muted">No reviews yet.</p>
        )}
        <Link to="/" className={`${QUIET} mt-6 inline-block`}>
          Start a review
        </Link>
      </section>
    )
  }

  if (jobQuery.isLoading) {
    return (
      <section className="glass rounded-[28px] p-12" aria-busy="true">
        <div className="shimmer mx-auto h-8 w-56 rounded-full" />
        <div className="shimmer mx-auto mt-8 h-14 w-48 rounded-full" />
      </section>
    )
  }

  if (jobQuery.isError || !jobQuery.data) {
    return (
      <section className="glass rounded-[28px] p-8 text-center">
        <p className="text-sm text-chip-red-text" role="alert">
          Could not load this review.
        </p>
        <Link to="/" className={`${QUIET} mt-4 inline-block`}>
          Start another review
        </Link>
      </section>
    )
  }

  const job = jobQuery.data
  const result = job.result || {}
  const sources = job.sources || {}
  const limited = limitedData(job)
  const finished = job.status === 'succeeded'
  const reportType = job.report_type ? String(job.report_type).toUpperCase() : 'Business'
  const heading = `${reportType} review${job.customer_name ? ` for ${job.customer_name}` : ''}`

  return (
    <section className="glass rounded-[28px] px-6 py-12 text-center sm:px-12 sm:py-16">
      <h1 className="text-[28px] font-semibold tracking-tight text-navy-900">{heading}</h1>
      {limited && finished ? (
        <p className="mt-2 text-sm text-muted" role="status">
          Some data was limited. Those sections are marked in the deck.
        </p>
      ) : null}

      {finished ? (
        <div className="mt-10">
          <button
            type="button"
            disabled={download.isPending}
            onClick={() => download.mutate()}
            className={`${PRIMARY} h-14 gap-2 px-10 text-base shadow-[0_10px_30px_rgba(15,31,56,0.28)]`}
          >
            <Download size={18} aria-hidden />
            {download.isPending
              ? 'Preparing…'
              : dlState === 'expired'
                ? 'Download again'
                : 'Download deck'}
          </button>
          {dlError ? (
            <p className="mt-3 text-sm text-chip-red-text" role="alert">
              {dlError}
            </p>
          ) : null}
        </div>
      ) : (
        <p className="mt-8 text-sm text-muted">
          This review is not finished.{' '}
          <Link to={`/run/${jobId}`} className={QUIET}>
            View progress
          </Link>
        </p>
      )}

      <div className="mt-8">
        <Link to="/" className={QUIET}>
          Start another review
        </Link>
      </div>

      <details className="mx-auto mt-10 max-w-[360px] text-left">
        <summary className="cursor-pointer text-center text-sm text-muted hover:text-navy-900">
          Details
        </summary>
        <ul className="mt-4 divide-y divide-navy-900/10 text-sm">
          {SOURCE_ORDER.map((key) => {
            const info = sources[key]
            return (
              <li key={key} className="flex items-baseline justify-between gap-4 py-2">
                <span className="text-navy-900">{PROGRESS_LABELS[key]}</span>
                <span className="text-muted">{sourceWord(String(info?.status || ''))}</span>
              </li>
            )
          })}
        </ul>
        {result.slide_count ? (
          <p className="mt-3 text-sm text-muted">{result.slide_count} slides</p>
        ) : null}
        {job.mode_reason ? (
          <p className="mt-1 text-sm text-muted">Cost was collected per account.</p>
        ) : null}
      </details>
    </section>
  )
}

function PastRuns({
  past,
  pastQueries,
}: {
  past: ReturnType<typeof loadPastJobs>
  pastQueries: { data?: Job; isLoading: boolean }[]
}) {
  return (
    <ul className="mt-6 divide-y divide-navy-900/10">
      {past.map((p, i) => {
        const status = pastQueries[i]?.data?.status || p.status || ''
        const done = status === 'succeeded'
        return (
          <li key={p.job_id}>
            <Link
              to={done ? `/results/${p.job_id}` : `/run/${p.job_id}`}
              className="flex items-baseline justify-between gap-4 py-3 text-navy-900 hover:text-navy-700"
            >
              <span className="truncate font-medium">{p.customer_name || 'Review'}</span>
              <span className="shrink-0 text-sm text-muted">
                {done ? 'Ready' : status === 'failed' ? 'Failed' : 'In progress'}
              </span>
            </Link>
          </li>
        )
      })}
    </ul>
  )
}
