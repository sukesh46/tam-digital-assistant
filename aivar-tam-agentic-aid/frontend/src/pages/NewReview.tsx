import { useMutation, useQuery } from '@tanstack/react-query'
import { Filter, Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createJob, getHealth, getPortfolio } from '../api/client'
import { SOURCE_LABELS, SOURCE_ORDER } from '../api/types'
import { StatusChip } from '../components/StatusChip'
import { shortModelName } from '../lib/format'
import { rememberJob } from '../lib/localJobs'
import {
  exclusiveEndToMonthInput,
  monthInputToExclusiveEnd,
  monthInputToStart,
  monthInputValue,
} from '../lib/period'
import { useDraft } from '../store/draft'

const ACCOUNT_RE = /^\d{12}$/

export function NewReviewPage() {
  const navigate = useNavigate()
  const draft = useDraft()
  const [search, setSearch] = useState('')
  const [addId, setAddId] = useState('')
  const [addError, setAddError] = useState('')
  const [formError, setFormError] = useState('')

  const portfolio = useQuery({
    queryKey: ['portfolio'],
    queryFn: ({ signal }) => getPortfolio(signal),
  })
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
  })

  const accounts = portfolio.data?.account_ids || []
  const filtered = useMemo(() => {
    const q = search.trim()
    if (!q) return accounts
    return accounts.filter((a) => a.includes(q))
  }, [accounts, search])

  const valid =
    draft.accountIds.length > 0 &&
    draft.accountIds.length <= 20 &&
    draft.customerName.trim().length > 0 &&
    draft.customerName.trim().length <= 80 &&
    draft.periodStart < draft.periodEnd

  const mutation = useMutation({
    mutationFn: () =>
      createJob({
        account_ids: draft.accountIds,
        period: { start: draft.periodStart, end: draft.periodEnd },
        customer_name: draft.customerName.trim(),
      }),
    onSuccess: (data) => {
      rememberJob({
        job_id: data.job_id,
        customer_name: draft.customerName.trim(),
        created_at: new Date().toISOString(),
        status: 'queued',
      })
      navigate(`/run/${data.job_id}`)
    },
    onError: (err: Error) => setFormError(err.message),
  })

  function tryAddAccount() {
    setAddError('')
    const id = addId.trim()
    if (!ACCOUNT_RE.test(id)) {
      setAddError('Account IDs must be exactly 12 digits.')
      return
    }
    if (!accounts.includes(id)) {
      setAddError('That account is not in your portfolio.')
      return
    }
    if (!draft.accountIds.includes(id)) draft.toggleAccount(id)
    setAddId('')
  }

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-[22px] font-semibold text-ink">New quarterly review</h2>
        <p className="mt-1 text-sm text-muted">
          Choose the customers&apos; accounts to include.
        </p>
      </div>

      <section className="rounded-[14px] border border-hairline">
        <div className="flex flex-wrap items-center gap-3 border-b border-hairline px-4 py-3">
          <div className="relative min-w-[220px] flex-1">
            <Search
              size={16}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
            />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search accounts"
              className="w-full rounded-[14px] border border-hairline bg-tile-bg py-2 pl-9 pr-3 text-sm outline-none focus:border-blue-4"
            />
          </div>
          <button
            type="button"
            className="inline-flex items-center gap-2 rounded-[14px] border border-hairline px-3 py-2 text-sm text-muted"
          >
            <Filter size={14} /> Filter
          </button>
          <span className="text-xs text-muted">
            {draft.accountIds.length} of 20 selected
          </span>
        </div>

        {portfolio.isLoading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 3 }, (_, i) => (
              <div key={i} className="shimmer h-12 rounded-[14px]" />
            ))}
          </div>
        ) : portfolio.isError ? (
          <p className="p-4 text-sm text-chip-red-text">
            Could not load portfolio. {(portfolio.error as Error).message}
          </p>
        ) : filtered.length === 0 ? (
          <p className="p-4 text-sm text-muted">No accounts in your portfolio yet.</p>
        ) : (
          <ul>
            {filtered.map((id) => {
              const checked = draft.accountIds.includes(id)
              return (
                <li
                  key={id}
                  className="flex items-center gap-3 border-t border-hairline px-4 py-3 first:border-t-0"
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => draft.toggleAccount(id)}
                    className="h-4 w-4 accent-blue-4"
                    aria-label={`Select account ${id}`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="font-mono text-sm text-ink">{id}</div>
                  </div>
                  <StatusChip label="In your portfolio" tone="blue" />
                </li>
              )
            })}
          </ul>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-4">
          <label className="block">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
              Customer name
            </span>
            <input
              value={draft.customerName}
              onChange={(e) => draft.setCustomerName(e.target.value)}
              maxLength={80}
              className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-blue-4"
              placeholder="Acme Corp"
            />
          </label>

          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
                Period start
              </span>
              <input
                type="month"
                value={monthInputValue(draft.periodStart)}
                onChange={(e) =>
                  draft.setPeriod(
                    monthInputToStart(e.target.value),
                    draft.periodEnd,
                  )
                }
                className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-blue-4"
              />
            </label>
            <label className="block">
              <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
                Period end (inclusive month)
              </span>
              <input
                type="month"
                value={exclusiveEndToMonthInput(draft.periodEnd)}
                onChange={(e) =>
                  draft.setPeriod(
                    draft.periodStart,
                    monthInputToExclusiveEnd(e.target.value),
                  )
                }
                className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-blue-4"
              />
            </label>
          </div>

          <div>
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
              Model
            </span>
            <div className="mt-1">
              <StatusChip
                label={
                  health.isLoading
                    ? 'Loading…'
                    : shortModelName(health.data?.model_id || 'unknown')
                }
                tone="blue"
              />
            </div>
          </div>

          <div>
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
              Add an account ID
            </span>
            <div className="mt-1 flex gap-2">
              <input
                value={addId}
                onChange={(e) => setAddId(e.target.value)}
                placeholder="123456789012"
                className="flex-1 rounded-[14px] border border-hairline px-3 py-2.5 font-mono text-sm outline-none focus:border-blue-4"
              />
              <button
                type="button"
                onClick={tryAddAccount}
                className="rounded-[14px] border border-hairline px-4 text-sm font-medium text-ink hover:bg-tile-bg"
              >
                Add
              </button>
            </div>
            {addError ? (
              <p className="mt-1 text-xs text-chip-red-text">{addError}</p>
            ) : null}
          </div>

          {formError ? (
            <p className="text-sm text-chip-red-text" role="alert">
              {formError}
            </p>
          ) : null}

          <button
            type="button"
            disabled={!valid || mutation.isPending}
            onClick={() => {
              setFormError('')
              mutation.mutate()
            }}
            className="rounded-[14px] bg-blue-4 px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
          >
            {mutation.isPending ? 'Starting…' : 'Generate QBR'}
          </button>
        </div>

        <aside className="rounded-[14px] border border-hairline bg-tile-bg p-4">
          <h3 className="text-sm font-semibold text-ink">What will be collected</h3>
          <p className="mt-1 text-xs text-muted">
            Seven sources across the customers&apos; accounts for the selected period.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {SOURCE_ORDER.map((key) => (
              <StatusChip key={key} label={SOURCE_LABELS[key]} tone="muted" />
            ))}
          </div>
        </aside>
      </div>
    </div>
  )
}
