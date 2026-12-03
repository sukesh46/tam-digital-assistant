import { useMutation, useQuery } from '@tanstack/react-query'
import { Filter, Search } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createJob, getHealth, getPortfolio } from '../api/client'
import {
  ApiError,
  PAYER_SOURCES,
  SOURCE_LABELS,
  SOURCE_ORDER,
  type CustomerRef,
} from '../api/types'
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

function normalizeCustomers(data: {
  customers?: CustomerRef[]
  account_ids?: string[]
  tam_id?: string
}): CustomerRef[] {
  if (data.customers && data.customers.length > 0) return data.customers
  // Legacy flat portfolio → one synthetic customer
  const accounts = data.account_ids || []
  if (!accounts.length) return []
  return [
    {
      customer_id: 'cust-default',
      customer_name: 'Customer',
      management_id: null,
      member_account_ids: accounts,
    },
  ]
}

export function NewReviewPage() {
  const navigate = useNavigate()
  const draft = useDraft()
  const [search, setSearch] = useState('')
  const [typedAccount, setTypedAccount] = useState('')
  const [typedError, setTypedError] = useState('')
  const [formError, setFormError] = useState('')
  const [mgmtBanner, setMgmtBanner] = useState<{
    member: string
    suggested?: string
  } | null>(null)

  const portfolio = useQuery({
    queryKey: ['portfolio'],
    queryFn: ({ signal }) => getPortfolio(signal),
  })
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
  })

  const customers = useMemo(
    () => normalizeCustomers(portfolio.data || {}),
    [portfolio.data],
  )

  const selectedCustomer = customers.find((c) => c.customer_id === draft.customerId)

  // Auto-select the first customer when portfolio loads / selection is stale.
  useEffect(() => {
    if (!customers.length) return
    const current = useDraft.getState().customerId
    if (current && customers.some((c) => c.customer_id === current)) return
    const first = customers[0]
    useDraft.getState().selectCustomer(first.customer_id, first.customer_name)
  }, [customers])

  const memberOptions = selectedCustomer?.member_account_ids || []
  // Portfolio members + any typed/cross-account IDs already selected.
  const displayAccounts = useMemo(() => {
    const extra = draft.accountIds.filter((a) => !memberOptions.includes(a))
    return [...memberOptions, ...extra]
  }, [memberOptions, draft.accountIds])
  const filtered = useMemo(() => {
    const q = search.trim()
    if (!q) return displayAccounts
    return displayAccounts.filter((a) => a.includes(q))
  }, [displayAccounts, search])

  const addTypedMember = () => {
    const id = typedAccount.trim()
    if (!/^\d{12}$/.test(id)) {
      setTypedError('Account ID must be exactly 12 digits.')
      return
    }
    if (draft.accountIds.includes(id)) {
      setTypedError('That account is already selected.')
      return
    }
    if (draft.accountIds.length >= 20) {
      setTypedError('At most 20 accounts can be selected.')
      return
    }
    draft.toggleAccount(id)
    setTypedAccount('')
    setTypedError('')
  }

  const mode1 = Boolean(draft.managementId)
  const modeBadge = mode1
    ? 'Mode 1 · management + members'
    : 'Mode 2 · members only'

  const incompleteMsg = useMemo(() => {
    if (!draft.customerId) return 'Choose a customer.'
    if (mode1 && draft.accountIds.length === 0) {
      return 'Add at least one member account, or clear the management account.'
    }
    if (!mode1 && draft.accountIds.length === 0) {
      return 'Select at least one account.'
    }
    return ''
  }, [draft.customerId, draft.accountIds.length, mode1])

  const valid =
    Boolean(draft.customerId) &&
    draft.accountIds.length > 0 &&
    draft.accountIds.length <= 20 &&
    draft.customerName.trim().length > 0 &&
    draft.customerName.trim().length <= 80 &&
    draft.periodStart < draft.periodEnd &&
    !incompleteMsg

  const mutation = useMutation({
    mutationFn: () =>
      createJob({
        customer_id: draft.customerId,
        management_id: draft.managementId || null,
        member_account_ids: draft.accountIds,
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
    onError: (err: Error) => {
      if (err instanceof ApiError && err.code === 'management_is_member') {
        const member = err.offending_ids[0] || draft.managementId
        const suggested = err.offending_ids[1]
        setMgmtBanner({ member, suggested })
        setFormError('')
        return
      }
      setMgmtBanner(null)
      setFormError(err.message)
    },
  })

  const mgmtInPortfolio =
    selectedCustomer?.management_id &&
    mgmtBanner?.suggested === selectedCustomer.management_id

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-[22px] font-semibold text-ink">New quarterly review</h2>
        <p className="mt-1 text-sm text-muted">
          Choose the customers&apos; accounts to include.
        </p>
      </div>

      {mgmtBanner ? (
        <div
          className="rounded-[14px] border border-[#F5D9A8] bg-[#FFF6E5] px-4 py-3 text-sm text-ink"
          role="status"
        >
          <p>
            Account {mgmtBanner.member} is a member account.
            {mgmtBanner.suggested
              ? ` Its management account is ${mgmtBanner.suggested}.`
              : ''}
          </p>
          {mgmtInPortfolio && mgmtBanner.suggested ? (
            <button
              type="button"
              className="mt-2 rounded-[8px] bg-white px-3 py-1.5 text-xs font-semibold text-blue-4 shadow-sm"
              onClick={() => {
                draft.setManagementId(mgmtBanner.suggested!)
                setMgmtBanner(null)
              }}
            >
              Use {mgmtBanner.suggested} instead
            </button>
          ) : null}
        </div>
      ) : null}

      <label className="block max-w-md">
        <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
          Customer
        </span>
        <select
          value={draft.customerId}
          onChange={(e) => {
            const c = customers.find((x) => x.customer_id === e.target.value)
            if (c) draft.selectCustomer(c.customer_id, c.customer_name)
            setMgmtBanner(null)
            setFormError('')
          }}
          className="mt-1 w-full rounded-[14px] border border-hairline bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-4"
          disabled={portfolio.isLoading || customers.length === 0}
        >
          {customers.length === 0 ? (
            <option value="">No customers in portfolio</option>
          ) : (
            customers.map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.customer_name}
              </option>
            ))
          )}
        </select>
      </label>

      <div className="space-y-1.5 max-w-xl">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
            Management account (optional)
          </span>
          <StatusChip label={modeBadge} tone={mode1 ? 'blue' : 'grey'} dot />
        </div>
        <select
          value={draft.managementId}
          onChange={(e) => {
            draft.setManagementId(e.target.value)
            setMgmtBanner(null)
          }}
          className="w-full rounded-[14px] border border-hairline bg-white px-3 py-2.5 text-sm text-ink outline-none focus:border-blue-4"
          aria-describedby="mgmt-help"
        >
          <option value="">Not using a management account</option>
          {selectedCustomer?.management_id ? (
            <option value={selectedCustomer.management_id}>
              {selectedCustomer.management_id}
            </option>
          ) : null}
        </select>
        <p id="mgmt-help" className="text-xs text-muted">
          Leave this empty to review member accounts on their own. Adding it lets us
          pull cost data for every member in one go, which is faster and cheaper.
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
              disabled={!draft.customerId}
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

        {!draft.customerId ? (
          <p className="p-4 text-sm text-muted">Select a customer to see member accounts.</p>
        ) : portfolio.isLoading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 3 }, (_, i) => (
              <div key={i} className="shimmer h-12 rounded-[14px]" />
            ))}
          </div>
        ) : portfolio.isError ? (
          <p className="p-4 text-sm text-chip-red-text">
            Could not load portfolio. {(portfolio.error as Error).message}
          </p>
        ) : filtered.length === 0 && !typedAccount ? (
          <p className="p-4 text-sm text-muted">No member accounts for this customer.</p>
        ) : (
          <ul>
            {filtered.map((id) => {
              const checked = draft.accountIds.includes(id)
              const inPortfolio = memberOptions.includes(id)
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
                  <StatusChip
                    label={inPortfolio ? 'In your portfolio' : 'Added'}
                    tone={inPortfolio ? 'blue' : 'grey'}
                  />
                </li>
              )
            })}
          </ul>
        )}

        <div className="border-t border-hairline px-4 py-3">
          <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
            Add member account ID
          </span>
          <div className="mt-1.5 flex flex-wrap gap-2">
            <input
              value={typedAccount}
              onChange={(e) => {
                setTypedAccount(e.target.value.replace(/\D/g, '').slice(0, 12))
                setTypedError('')
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  addTypedMember()
                }
              }}
              placeholder="12-digit account ID"
              inputMode="numeric"
              className="min-w-[220px] flex-1 rounded-[14px] border border-hairline bg-white px-3 py-2 font-mono text-sm outline-none focus:border-blue-4"
              disabled={!draft.customerId}
              aria-describedby="typed-member-help"
            />
            <button
              type="button"
              onClick={addTypedMember}
              disabled={!draft.customerId || typedAccount.length !== 12}
              className="rounded-[14px] border border-hairline bg-white px-4 py-2 text-sm font-semibold text-ink disabled:cursor-not-allowed disabled:opacity-40"
            >
              Add
            </button>
          </div>
          <p id="typed-member-help" className="mt-1.5 text-xs text-muted">
            For a work account that trusts this app&apos;s runtime role (same role
            name, no ExternalId). Prerequisites must already exist in that account.
          </p>
          {typedError ? (
            <p className="mt-1 text-sm text-chip-amber" role="status">
              {typedError}
            </p>
          ) : null}
        </div>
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
                  draft.setPeriod(monthInputToStart(e.target.value), draft.periodEnd)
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
            <div className="mt-1 flex flex-wrap gap-2">
              <StatusChip
                label={
                  health.isLoading
                    ? 'Loading…'
                    : shortModelName(health.data?.model_id || 'unknown')
                }
                tone="blue"
              />
              {health.data?.execution_mode ? (
                <StatusChip
                  label={`Exec · ${health.data.execution_mode}`}
                  tone="grey"
                />
              ) : null}
            </div>
          </div>

          {incompleteMsg ? (
            <p className="text-sm text-chip-amber" role="status">
              {incompleteMsg}
            </p>
          ) : null}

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
              setMgmtBanner(null)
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
            {mode1
              ? ' Mode 1 pulls payer-scoped cost in one pass.'
              : ' Without a management account, payer-scoped sources run per member.'}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {SOURCE_ORDER.map((key) => {
              const payerDimmed = !mode1 && PAYER_SOURCES.has(key)
              return (
                <span
                  key={key}
                  className={payerDimmed ? 'opacity-40' : undefined}
                  title={
                    payerDimmed
                      ? 'Payer-scoped — add a management account for a single pass'
                      : undefined
                  }
                >
                  <StatusChip
                    label={SOURCE_LABELS[key]}
                    tone={payerDimmed ? 'muted' : 'blue'}
                  />
                </span>
              )
            })}
          </div>
        </aside>
      </div>
    </div>
  )
}
