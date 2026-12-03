import { useMutation, useQuery } from '@tanstack/react-query'
import { useVirtualizer } from '@tanstack/react-virtual'
import { ChevronDown, Copy, Filter, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createJob, getHealth, getPortfolio, getRegistry } from '../api/client'
import { ApiError, type RegistryOrganisation } from '../api/types'
import { StatusChip } from '../components/StatusChip'
import {
  countVisibleAccounts,
  emptyFilters,
  filterOrganisations,
  type RegistryFilters,
} from '../lib/filter'
import { shortModelName } from '../lib/format'
import { rememberJob } from '../lib/localJobs'
import { managementMode } from '../lib/managementMode'
import {
  exclusiveEndToMonthInput,
  monthInputToExclusiveEnd,
  monthInputToStart,
  monthInputValue,
} from '../lib/period'
import { getRequestedBy } from '../lib/requestedBy'
import {
  clearOrgSelection,
  countSelectedOrgs,
  pruneRemovedAccounts,
  selectAllInOrg,
} from '../lib/selection'
import { useDraft } from '../store/draft'

function copyText(text: string) {
  void navigator.clipboard?.writeText(text)
}

export function NewReviewPage() {
  const navigate = useNavigate()
  const draft = useDraft()
  const [filters, setFilters] = useState<RegistryFilters>(emptyFilters())
  const [filterOpen, setFilterOpen] = useState(false)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [formError, setFormError] = useState('')
  const [toast, setToast] = useState('')
  const listParent = useRef<HTMLDivElement>(null)

  const registry = useQuery({
    queryKey: ['registry'],
    queryFn: async ({ signal }) => {
      try {
        return await getRegistry(signal)
      } catch {
        // Fallback to legacy portfolio until registry is deployed.
        const p = await getPortfolio(signal)
        return {
          version: 0,
          organisations: (p.customers || []).map((c) => ({
            org_id: c.customer_id,
            display_name: c.customer_name,
            management_id: c.management_id,
            management_status: c.management_id ? 'verified' : 'unverified',
            accounts: c.member_account_ids.map((account_id) => ({
              account_id,
              name: account_id,
              status: 'verified',
            })),
          })),
        }
      }
    },
    refetchInterval: 15_000,
    refetchOnWindowFocus: true,
  })

  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
  })

  const organisations = useMemo(
    () => registry.data?.organisations || [],
    [registry.data],
  )
  const maxAccounts = health.data?.max_accounts || 60

  useEffect(() => {
    if (!organisations.length) return
    const { next, removed } = pruneRemovedAccounts(draft.accountIds, organisations)
    if (removed.length) {
      draft.setAccounts(next)
      setToast(`${removed.length} selected account(s) were removed from the registry.`)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- draft setter is stable
  }, [organisations, draft.accountIds])

  useEffect(() => {
    if (organisations.length > 5) {
      setExpanded({})
    } else {
      const all: Record<string, boolean> = {}
      for (const o of organisations) all[o.org_id] = true
      setExpanded(all)
    }
  }, [organisations])

  useEffect(() => {
    if (!draft.customerName && organisations[0]) {
      draft.setCustomerName(organisations[0].display_name)
    }
  }, [organisations, draft.customerName, draft])

  const filtered = useMemo(
    () => filterOrganisations(organisations, filters),
    [organisations, filters],
  )
  const visibleCount = countVisibleAccounts(filtered)
  const orgCount = countSelectedOrgs(draft.accountIds, organisations)
  const mode = managementMode(
    draft.accountIds,
    organisations,
    draft.useManagement,
  )
  const spansOrgs = mode.mode_reason === 'spans_organisations' || orgCount > 1

  const debounceRef = useRef<number | null>(null)
  const onSearch = (value: string) => {
    if (debounceRef.current) window.clearTimeout(debounceRef.current)
    debounceRef.current = window.setTimeout(() => {
      setFilters((f) => ({ ...f, query: value }))
    }, 150)
  }

  const softWarn = draft.accountIds.length > Math.min(20, maxAccounts * 0.5)
  const overLimit = draft.accountIds.length > maxAccounts
  const incomplete =
    draft.accountIds.length === 0
      ? 'Select at least one account.'
      : draft.customerName.trim().length === 0
        ? 'Enter a customer name for the deck.'
        : ''

  const valid =
    !incomplete &&
    !overLimit &&
    draft.customerName.trim().length <= 80 &&
    draft.periodStart < draft.periodEnd

  const virtualizer = useVirtualizer({
    count: filtered.length,
    getScrollElement: () => listParent.current,
    estimateSize: () => 120,
    overscan: 4,
  })

  const mutation = useMutation({
    mutationFn: () => {
      const requested_by = getRequestedBy()
      const singleOrg = orgCount === 1
        ? organisations.find((o) =>
            o.accounts.some((a) => draft.accountIds.includes(a.account_id)),
          )
        : undefined
      if (singleOrg) {
        return createJob({
          customer_id: singleOrg.org_id,
          customer_name: draft.customerName.trim(),
          member_account_ids: draft.accountIds,
          management_id: mode.management_id,
          use_management: draft.useManagement && mode.qualifies,
          period: { start: draft.periodStart, end: draft.periodEnd },
          report_type: draft.reportType,
          requested_by,
        })
      }
      return createJob({
        account_ids: draft.accountIds,
        customer_name: draft.customerName.trim(),
        period: { start: draft.periodStart, end: draft.periodEnd },
        report_type: draft.reportType,
        requested_by,
        use_management: false,
      })
    },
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
      setFormError(
        err instanceof ApiError ? err.message : err.message || 'Could not start review',
      )
    },
  })

  return (
    <div className="space-y-6 pb-28">
      <div>
        <h2 className="text-[22px] font-semibold text-navy-900">New review</h2>
        <p className="mt-1 text-sm text-muted">
          Tick the customers&apos; accounts to include in one deck.
        </p>
      </div>

      {toast ? (
        <p className="rounded-[12px] bg-navy-50 px-3 py-2 text-sm text-navy-900" role="status">
          {toast}
        </p>
      ) : null}

      {spansOrgs && draft.accountIds.length > 0 ? (
        <p
          className="rounded-[12px] border border-[#F5D9A8] bg-[#FFF6E5] px-3 py-2 text-sm text-ink"
          role="status"
        >
          Cost data will be collected per account because the selection spans
          organisations.
        </p>
      ) : null}

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-[220px] flex-1">
          <Search
            size={16}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
          />
          <input
            defaultValue={filters.query}
            onChange={(e) => onSearch(e.target.value)}
            placeholder="Search name or account ID"
            className="w-full rounded-[14px] border border-hairline bg-tile-bg py-2 pl-9 pr-3 text-sm outline-none focus:border-navy-700"
          />
        </div>
        <div className="relative">
          <button
            type="button"
            className="inline-flex items-center gap-2 rounded-[14px] border border-hairline px-3 py-2 text-sm text-muted"
            onClick={() => setFilterOpen((v) => !v)}
            aria-expanded={filterOpen}
          >
            <Filter size={14} /> Filter
          </button>
          {filterOpen ? (
            <div className="absolute right-0 z-20 mt-2 w-56 rounded-[14px] border border-hairline bg-white p-3 shadow-lg">
              <label className="block text-xs font-semibold text-muted">Status</label>
              {['verified', 'unverified', 'unreachable'].map((s) => (
                <label key={s} className="mt-1 flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={filters.statuses.includes(s)}
                    onChange={(e) =>
                      setFilters((f) => ({
                        ...f,
                        statuses: e.target.checked
                          ? [...f.statuses, s]
                          : f.statuses.filter((x) => x !== s),
                      }))
                    }
                  />
                  {s}
                </label>
              ))}
            </div>
          ) : null}
        </div>
        <p className="text-xs text-muted" aria-live="polite">
          {visibleCount} results
          {filters.query ? ` for “${filters.query}”` : ''}
        </p>
      </div>

      {registry.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="shimmer h-24 rounded-[14px]" />
          ))}
        </div>
      ) : registry.isError ? (
        <p className="text-sm text-chip-red-text">
          Could not load the registry. {(registry.error as Error).message}
        </p>
      ) : (
        <div
          ref={listParent}
          className="max-h-[520px] overflow-auto rounded-[14px] border border-hairline"
        >
          <div
            style={{ height: virtualizer.getTotalSize(), position: 'relative' }}
          >
            {virtualizer.getVirtualItems().map((row) => {
              const org = filtered[row.index]!
              return (
                <div
                  key={org.org_id}
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    transform: `translateY(${row.start}px)`,
                  }}
                >
                  <OrgCard
                    org={org}
                    expanded={Boolean(expanded[org.org_id])}
                    selected={draft.accountIds}
                    maxAccounts={maxAccounts}
                    onToggleExpand={() =>
                      setExpanded((e) => ({
                        ...e,
                        [org.org_id]: !e[org.org_id],
                      }))
                    }
                    onToggleAccount={(id) => draft.toggleAccount(id, maxAccounts)}
                    onSelectAll={() =>
                      draft.setAccounts(
                        selectAllInOrg(draft.accountIds, org, maxAccounts),
                      )
                    }
                    onClear={() =>
                      draft.setAccounts(clearOrgSelection(draft.accountIds, org))
                    }
                  />
                </div>
              )
            })}
          </div>
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
            Customer name on the deck
          </span>
          <input
            value={draft.customerName}
            onChange={(e) => draft.setCustomerName(e.target.value)}
            maxLength={80}
            className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-navy-700"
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
              className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-navy-700"
            />
          </label>
          <label className="block">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
              Period end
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
              className="mt-1 w-full rounded-[14px] border border-hairline px-3 py-2.5 text-sm outline-none focus:border-navy-700"
            />
          </label>
        </div>
      </div>

      <p className="text-xs text-muted">
        Model {shortModelName(health.data?.model_id || '…')}
        {health.data?.max_accounts
          ? ` · max ${health.data.max_accounts} accounts`
          : ''}
      </p>

      {softWarn && !overLimit ? (
        <p className="text-sm text-chip-amber" role="status">
          Large selections take longer and cost more (Cost Explorer is billed per
          request).
        </p>
      ) : null}
      {overLimit ? (
        <p className="text-sm text-chip-red-text" role="alert">
          Above the hard limit of {maxAccounts} accounts. Remove some to continue.
        </p>
      ) : null}
      {incomplete ? (
        <p className="text-sm text-chip-amber" role="status">
          {incomplete}
        </p>
      ) : null}
      {formError ? (
        <p className="text-sm text-chip-red-text" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-hairline bg-white/95 px-4 py-3 backdrop-blur">
        <div className="mx-auto flex max-w-[1120px] flex-wrap items-center gap-3">
          <span className="text-sm text-navy-900">
            {draft.accountIds.length} accounts · {orgCount} organisations
          </span>
          <div
            className="inline-flex rounded-full bg-tile-bg p-1"
            role="group"
            aria-label="Report type"
          >
            {(['sbr', 'qbr'] as const).map((t) => (
              <button
                key={t}
                type="button"
                className={`rounded-full px-3 py-1 text-xs font-semibold uppercase ${
                  draft.reportType === t
                    ? 'bg-navy-900 text-white'
                    : 'text-muted'
                }`}
                onClick={() => draft.setReportType(t)}
              >
                {t}
              </button>
            ))}
          </div>
          {mode.qualifies ? (
            <label className="inline-flex items-center gap-2 text-sm text-ink">
              <input
                type="checkbox"
                checked={draft.useManagement}
                onChange={(e) => draft.setUseManagement(e.target.checked)}
                className="accent-navy-900"
              />
              Use management account for cost data
            </label>
          ) : null}
          <button
            type="button"
            disabled={!valid || mutation.isPending}
            onClick={() => {
              setFormError('')
              mutation.mutate()
            }}
            className="ml-auto rounded-[14px] bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
          >
            {mutation.isPending
              ? 'Starting…'
              : `Generate ${draft.reportType.toUpperCase()}`}
          </button>
        </div>
      </div>
    </div>
  )
}

function OrgCard({
  org,
  expanded,
  selected,
  maxAccounts,
  onToggleExpand,
  onToggleAccount,
  onSelectAll,
  onClear,
}: {
  org: RegistryOrganisation
  expanded: boolean
  selected: string[]
  maxAccounts: number
  onToggleExpand: () => void
  onToggleAccount: (id: string) => void
  onSelectAll: () => void
  onClear: () => void
}) {
  const selectedInOrg = org.accounts.filter((a) =>
    selected.includes(a.account_id),
  ).length

  return (
    <section className="border-b border-hairline bg-white shadow-[0_8px_24px_rgba(15,31,56,0.04)]">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <button
          type="button"
          className="rounded-full p-1 text-muted hover:bg-navy-50"
          aria-expanded={expanded}
          aria-label={expanded ? 'Collapse' : 'Expand'}
          onClick={onToggleExpand}
        >
          <ChevronDown
            size={18}
            className={`transition ${expanded ? 'rotate-0' : '-rotate-90'}`}
          />
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-navy-900">{org.display_name}</h3>
            <StatusChip
              label={`${org.accounts.length} accounts · ${selectedInOrg} selected`}
              tone="blue"
            />
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
            {org.management_id ? (
              <span className="inline-flex items-center gap-1 font-mono">
                mgmt {org.management_id}
                <button
                  type="button"
                  className="rounded p-0.5 hover:bg-navy-50"
                  aria-label="Copy management account ID"
                  onClick={() => copyText(org.management_id!)}
                >
                  <Copy size={12} />
                </button>
              </span>
            ) : (
              <span>No management account</span>
            )}
            <StatusChip
              label={String(org.management_status)}
              tone={org.management_status === 'verified' ? 'green' : 'amber'}
            />
          </div>
        </div>
        <button
          type="button"
          className="text-xs font-semibold text-navy-700"
          onClick={onSelectAll}
        >
          Select all
        </button>
        <button
          type="button"
          className="text-xs font-semibold text-muted"
          onClick={onClear}
        >
          Clear
        </button>
      </div>
      {expanded ? (
        <ul>
          {org.accounts.map((acct) => {
            const checked = selected.includes(acct.account_id)
            return (
              <li
                key={acct.account_id}
                className={`flex items-center gap-3 border-t border-hairline px-4 py-2.5 ${
                  checked ? 'bg-navy-900 text-white' : ''
                }`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggleAccount(acct.account_id)}
                  className="h-4 w-4 accent-navy-900"
                  aria-label={`Select ${acct.name || acct.account_id}`}
                  disabled={!checked && selected.length >= maxAccounts}
                />
                <div className="min-w-0 flex-1">
                  <div className={`text-sm font-medium ${checked ? 'text-white' : 'text-ink'}`}>
                    {acct.name || acct.account_id}
                  </div>
                  <div
                    className={`font-mono text-xs ${checked ? 'text-navy-100' : 'text-muted'}`}
                  >
                    {acct.account_id}
                    <button
                      type="button"
                      className="ml-2 inline-flex rounded p-0.5 hover:bg-white/10"
                      aria-label="Copy account ID"
                      onClick={() => copyText(acct.account_id)}
                    >
                      <Copy size={12} />
                    </button>
                  </div>
                </div>
                <span
                  className={`h-2 w-2 rounded-full ${
                    acct.status === 'verified'
                      ? 'bg-chip-green-text'
                      : 'bg-chip-amber'
                  }`}
                  aria-label={acct.status || 'status'}
                />
                {acct.environment ? (
                  <StatusChip
                    label={acct.environment}
                    tone={checked ? 'blue' : 'grey'}
                  />
                ) : null}
              </li>
            )
          })}
        </ul>
      ) : null}
    </section>
  )
}
