import { useMutation, useQueries, useQuery } from '@tanstack/react-query'
import { Download, FileSpreadsheet } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getDownloadUrl, getJob } from '../api/client'
import { SOURCE_LABELS, SOURCE_ORDER, type Job } from '../api/types'
import { Heatmap } from '../components/Heatmap'
import { KpiTile } from '../components/KpiTile'
import { StatusChip } from '../components/StatusChip'
import { fileNameFromKey } from '../lib/format'
import { loadPastJobs } from '../lib/localJobs'

type DlState = 'idle' | 'preparing' | 'ready' | 'expired'

function sectionTone(status: string) {
  switch (status) {
    case 'ok':
      return { tone: 'green' as const, label: 'Collected' }
    case 'insufficient':
      return { tone: 'amber' as const, label: 'Limited data' }
    case 'denied':
    case 'error':
      return { tone: 'red' as const, label: 'Error' }
    default:
      return { tone: 'grey' as const, label: 'Not collected' }
  }
}

function limitedBanner(job: Job): boolean {
  const insuff = job.result?.insufficient_sections || []
  if (insuff.length) return true
  const sources = job.sources || {}
  return Object.values(sources).some((s) => s.status !== 'ok')
}

export function ResultsPage() {
  const { jobId } = useParams()
  const [dlState, setDlState] = useState<DlState>('idle')
  const [dlError, setDlError] = useState('')

  const jobQuery = useQuery({
    queryKey: ['job', jobId],
    enabled: Boolean(jobId),
    queryFn: ({ signal }) => getJob(jobId!, signal),
  })

  const past = useMemo(() => loadPastJobs(), [jobId, jobQuery.dataUpdatedAt])
  const pastQueries = useQueries({
    queries: past.slice(0, 8).map((p) => ({
      queryKey: ['job', p.job_id],
      queryFn: ({ signal }: { signal?: AbortSignal }) => getJob(p.job_id, signal),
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
      <div className="space-y-6">
        <div>
          <h2 className="text-[22px] font-semibold text-ink">Results</h2>
          <p className="mt-1 text-sm text-muted">
            Open a completed review, or start a{' '}
            <Link className="text-blue-4 underline" to="/">
              New Review
            </Link>
            .
          </p>
        </div>
        <PastRuns past={past} pastQueries={pastQueries} />
      </div>
    )
  }

  if (jobQuery.isLoading) {
    return (
      <div className="space-y-3">
        <div className="shimmer h-8 w-48 rounded" />
        <div className="shimmer h-24 rounded-[14px]" />
      </div>
    )
  }

  if (jobQuery.isError || !jobQuery.data) {
    return (
      <p className="text-sm text-chip-red-text">
        Could not load results. {(jobQuery.error as Error)?.message}
      </p>
    )
  }

  const job = jobQuery.data
  const result = job.result || {}
  const slides = String(result.slide_count ?? '—')
  const sources = job.sources || {}
  const sourceKeys = Object.keys(sources)
  const collected = sourceKeys.filter((k) => sources[k]?.status === 'ok').length
  const insuffCount =
    result.insufficient_sections?.length ??
    sourceKeys.filter((k) => sources[k]?.status === 'insufficient').length
  const buildMode = String(result.build_mode || '—')
  const limited = limitedBanner(job)

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold text-ink">Results</h2>
          <p className="mt-1 text-sm text-muted">
            {job.customer_name || 'Quarterly review'} ·{' '}
            <span className="font-mono text-xs">{jobId}</span>
          </p>
        </div>
        {limited ? (
          <StatusChip label="Completed with limited data" tone="amber" dot />
        ) : (
          <StatusChip label="Complete" tone="green" dot />
        )}
      </div>

      {limited ? (
        <div
          className="rounded-[14px] border border-chip-amber bg-[#FFF6E5] px-4 py-3 text-sm text-ink"
          role="status"
        >
          This deck was generated with limited data. Sources that were unavailable
          are marked &apos;Insufficient data&apos; in the deck.
        </div>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Slides" value={slides} />
        <KpiTile label="Sources collected" value={`${collected}/7`} />
        <KpiTile label="Insufficient sections" value={String(insuffCount)} />
        <KpiTile label="Build mode" value={buildMode} />
      </div>

      <div className="flex flex-wrap items-center gap-4 rounded-[14px] border border-hairline p-4">
        <div className="flex h-12 w-12 items-center justify-center rounded-[14px] bg-tile-bg text-blue-4">
          <FileSpreadsheet size={22} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold text-ink">
            {fileNameFromKey(result.s3_key)}
          </div>
          <div className="text-xs text-muted">
            {dlState === 'expired'
              ? 'Download link expired — request again'
              : 'Presigned download · expires in 15 minutes'}
          </div>
          {dlError ? (
            <p className="text-xs text-chip-red-text">{dlError}</p>
          ) : null}
        </div>
        <button
          type="button"
          disabled={job.status !== 'succeeded' || download.isPending}
          onClick={() => download.mutate()}
          className="inline-flex items-center gap-2 rounded-[14px] bg-blue-4 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-40"
        >
          <Download size={16} />
          {download.isPending
            ? 'Preparing…'
            : dlState === 'expired'
              ? 'Re-request download'
              : 'Download'}
        </button>
      </div>

      <Heatmap job={job} />

      <section>
        <h3 className="mb-3 text-[22px] font-semibold text-ink">Sections</h3>
        <ul className="divide-y divide-hairline rounded-[14px] border border-hairline">
          {SOURCE_ORDER.map((key) => {
            const info = sources[key]
            const st = String(info?.status || 'insufficient')
            const chip = sectionTone(st)
            return (
              <li
                key={key}
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
              >
                <div>
                  <div className="text-sm font-semibold text-ink">
                    {SOURCE_LABELS[key]}
                  </div>
                  {info?.reason && st !== 'ok' ? (
                    <p className="text-xs text-muted">{info.reason}</p>
                  ) : null}
                </div>
                <StatusChip label={chip.label} tone={chip.tone} />
              </li>
            )
          })}
        </ul>
      </section>

      <section className="rounded-[14px] border border-dashed border-hairline bg-tile-bg p-6 text-center">
        <p className="text-sm font-semibold text-ink">Preview coming later</p>
        <p className="mt-1 text-xs text-muted">
          In-browser slide preview is not available in v1.
        </p>
      </section>

      <PastRuns past={past} pastQueries={pastQueries} />
    </div>
  )
}

function PastRuns({
  past,
  pastQueries,
}: {
  past: ReturnType<typeof loadPastJobs>
  pastQueries: { data?: Job; isLoading: boolean }[]
}) {
  if (!past.length) return null
  return (
    <section>
      <h3 className="mb-3 text-sm font-semibold text-ink">Past runs</h3>
      <ul className="divide-y divide-hairline rounded-[14px] border border-hairline">
        {past.map((p, i) => {
          const remote = pastQueries[i]?.data
          const status = remote?.status || p.status || '—'
          return (
            <li
              key={p.job_id}
              className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
            >
              <div>
                <div className="text-sm font-semibold text-ink">
                  {p.customer_name || 'Review'}
                </div>
                <div className="font-mono text-[11px] text-muted">{p.job_id}</div>
              </div>
              <div className="flex items-center gap-2">
                <StatusChip
                  label={String(status)}
                  tone={
                    status === 'succeeded'
                      ? 'green'
                      : status === 'failed'
                        ? 'red'
                        : 'blue'
                  }
                />
                <Link
                  to={
                    status === 'succeeded'
                      ? `/results/${p.job_id}`
                      : `/run/${p.job_id}`
                  }
                  className="text-sm font-medium text-blue-4"
                >
                  Open
                </Link>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
