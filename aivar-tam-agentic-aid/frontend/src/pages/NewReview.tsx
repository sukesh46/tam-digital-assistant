import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createJob, getHealth } from '../api/client'
import { loadRegistry } from '../api/registry'
import { ApiError, type RegistryResponse } from '../api/types'
import { FilterPopover } from '../components/FilterPopover'
import { OrgCard } from '../components/OrgCard'
import { Toast } from '../components/Toast'
import { VirtualList } from '../components/VirtualList'
import { suggestedCustomerName } from '../lib/customerName'
import {
  countVisibleAccounts,
  emptyFilters,
  filterOptions,
  filterOrganisations,
  type RegistryFilters,
} from '../lib/filter'
import { pluralize, shortModelName } from '../lib/format'
import { rememberJob } from '../lib/localJobs'
import {
  canUseSuggested,
  parseManagementIsMember,
  type MgmtBanner,
} from '../lib/managementError'
import { managementMode } from '../lib/managementMode'
import {
  exclusiveEndToMonthInput,
  monthInputToExclusiveEnd,
  monthInputToStart,
  monthInputValue,
} from '../lib/period'
import { loadSeen, newAccountIds, saveSeen } from '../lib/registryDiff'
import type { RegistrySnapshot } from '../lib/registryFetch'
import { getRequestedBy } from '../lib/requestedBy'
import {
  clearOrgSelection,
  countSelectedOrgs,
  pruneRemovedAccounts,
  selectAllCapMessage,
  selectAllInOrgCapped,
} from '../lib/selection'
import { generateBlocker, MAX_CUSTOMER_NAME } from '../lib/validation'
import { useDebouncedCallback } from '../lib/useDebouncedCallback'
import { useDraft } from '../store/draft'

const REGISTRY_KEY = ['registry']
const EMPTY_ORGS: RegistryResponse['organisations'] = []
/** Up to this many organisations start expanded; more start collapsed. */
const EXPAND_ALL_UP_TO = 5

export function NewReviewPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const draft = useDraft()
  const setAccounts = useDraft((s) => s.setAccounts)
  const setNotice = useDraft((s) => s.setNotice)
  const toast = draft.notice
  const [filters, setFilters] = useState<RegistryFilters>(emptyFilters())
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [formError, setFormError] = useState('')
  const [mgmtBanner, setMgmtBanner] = useState<MgmtBanner | null>(null)
  const dismissToast = useCallback(() => setNotice(''), [setNotice])
  // A stale notice should not greet the user on their next visit.
  useEffect(() => dismissToast, [dismissToast])

  const registry = useQuery({
    queryKey: REGISTRY_KEY,
    // Conditional GET: the previous snapshot supplies the ETag and is kept on 304.
    queryFn: ({ signal }) =>
      loadRegistry(queryClient.getQueryData<RegistrySnapshot>(REGISTRY_KEY), signal),
    refetchInterval: 15_000,
    refetchOnWindowFocus: true,
  })

  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => getHealth(signal),
  })

  const registryData = registry.data?.data
  const organisations = registryData?.organisations ?? EMPTY_ORGS
  const maxAccounts = health.data?.max_accounts || 60

  // "New" pills: compare against what the user had seen when they last left
  // this page, then record the current registry as seen when they leave again.
  const [seenAtOpen] = useState(() => loadSeen())
  const newIds = useMemo(
    () => (registryData ? newAccountIds(registryData, seenAtOpen) : new Set<string>()),
    [registryData, seenAtOpen],
  )
  const latestRegistry = useRef<RegistryResponse | undefined>(undefined)
  useEffect(() => {
    latestRegistry.current = registryData
  }, [registryData])
  useEffect(() => {
    const save = () => {
      if (latestRegistry.current) saveSeen(latestRegistry.current)
    }
    window.addEventListener('pagehide', save)
    return () => {
      window.removeEventListener('pagehide', save)
      save()
    }
  }, [])

  // Drop selected accounts that left the registry (including an emptied registry).
  useEffect(() => {
    if (!registryData) return
    const { next, removed } = pruneRemovedAccounts(
      useDraft.getState().accountIds,
      registryData.organisations,
    )
    if (removed.length) {
      setAccounts(next)
      setNotice(
        `${pluralize(removed.length, 'selected account')} ${
          removed.length === 1 ? 'was' : 'were'
        } removed from the registry.`,
      )
    }
  }, [registryData, draft.accountIds, setAccounts, setNotice])

  const filtered = useMemo(
    () => filterOrganisations(organisations, filters),
    [organisations, filters],
  )
  const options = useMemo(() => filterOptions(organisations), [organisations])
  const visibleCount = countVisibleAccounts(filtered)
  const selectedSet = useMemo(() => new Set(draft.accountIds), [draft.accountIds])
  const orgCount = countSelectedOrgs(draft.accountIds, organisations)
  const mode = managementMode(draft.accountIds, organisations, draft.useManagement)
  const spansOrgs = mode.mode_reason === 'spans_organisations' || orgCount > 1
  const selectedOrg = useMemo(
    () =>
      orgCount === 1
        ? organisations.find((o) => o.accounts.some((a) => selectedSet.has(a.account_id)))
        : undefined,
    [orgCount, organisations, selectedSet],
  )

  const onSearch = useDebouncedCallback(
    (value: string) => setFilters((f) => ({ ...f, query: value })),
    150,
  )

  // The name follows the selection until the user edits it.
  const customerName = draft.customerNameTouched
    ? draft.customerName
    : suggestedCustomerName(draft.accountIds, organisations)

  const softWarn = draft.accountIds.length > Math.min(20, maxAccounts * 0.5)
  const blocker = generateBlocker({
    accountCount: draft.accountIds.length,
    maxAccounts,
    customerName,
    periodStart: draft.periodStart,
    periodEnd: draft.periodEnd,
  })

  const mutation = useMutation({
    mutationFn: () => {
      const requested_by = getRequestedBy() || undefined
      const base = {
        customer_name: customerName.trim(),
        period: { start: draft.periodStart, end: draft.periodEnd },
        report_type: draft.reportType,
        requested_by,
      }
      if (selectedOrg) {
        return createJob({
          ...base,
          customer_id: selectedOrg.org_id,
          member_account_ids: draft.accountIds,
          management_id: mode.management_id,
          use_management: draft.useManagement && mode.qualifies,
        })
      }
      return createJob({
        ...base,
        account_ids: draft.accountIds,
        use_management: false,
      })
    },
    onSuccess: (data) => {
      rememberJob({
        job_id: data.job_id,
        customer_name: customerName.trim(),
        created_at: new Date().toISOString(),
        status: 'queued',
      })
      navigate(`/run/${data.job_id}`)
    },
    onError: (err: Error) => {
      const banner = parseManagementIsMember(err)
      if (banner) {
        setMgmtBanner(banner)
        setFormError('')
        return
      }
      setMgmtBanner(null)
      setFormError(
        err instanceof ApiError ? err.message : err.message || 'Could not start review',
      )
    },
  })

  const selectAll = (org: RegistryResponse['organisations'][number]) => {
    const r = selectAllInOrgCapped(draft.accountIds, org, maxAccounts)
    setAccounts(r.next)
    setNotice(selectAllCapMessage({ ...r, maxAccounts }))
  }

  return (
    <div className="space-y-6 pb-28">
      <div>
        <h2 className="text-[22px] font-semibold text-navy-900">New review</h2>
        <p className="mt-1 text-sm text-muted">
          Tick the customers&apos; accounts to include in one deck.
        </p>
      </div>

      {toast ? <Toast message={toast} onDismiss={dismissToast} /> : null}

      {mgmtBanner ? (
        <div
          className="rounded-[14px] border border-chip-amber-border bg-chip-amber-bg px-4 py-3 text-sm text-ink"
          role="status"
        >
          <p>
            Account {mgmtBanner.member} is a member account.
            {mgmtBanner.suggested
              ? ` Its management account is ${mgmtBanner.suggested}.`
              : ''}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            {canUseSuggested(mgmtBanner, selectedOrg) ? (
              <button
                type="button"
                className="rounded-[8px] bg-white px-3 py-1.5 text-xs font-semibold text-navy-700 shadow-sm"
                onClick={() => {
                  draft.setUseManagement(true)
                  setMgmtBanner(null)
                  setFormError('')
                }}
              >
                Use {mgmtBanner.suggested} instead
              </button>
            ) : null}
            <button
              type="button"
              className="text-xs font-semibold text-muted"
              onClick={() => setMgmtBanner(null)}
            >
              Dismiss
            </button>
          </div>
        </div>
      ) : null}

      {spansOrgs && draft.accountIds.length > 0 ? (
        <p
          className="rounded-[12px] border border-chip-amber-border bg-chip-amber-bg px-3 py-2 text-sm text-ink"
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
            aria-hidden
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
          />
          <input
            type="search"
            aria-label="Search accounts"
            defaultValue=""
            onChange={(e) => onSearch(e.target.value)}
            placeholder="Search name or account ID"
            className="w-full rounded-[14px] border border-hairline bg-tile-bg py-2 pl-9 pr-3 text-sm outline-none focus:border-navy-700"
          />
        </div>
        <FilterPopover filters={filters} options={options} onChange={setFilters} />
        <p className="text-xs text-muted" aria-live="polite">
          {`${pluralize(visibleCount, 'result')}${
            filters.query ? ` for “${filters.query}”` : ''
          }`}
        </p>
      </div>

      {registry.isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="shimmer h-24 rounded-[14px]" />
          ))}
        </div>
      ) : registry.isError ? (
        <p className="text-sm text-chip-red-text" role="alert">
          {registry.error instanceof ApiError &&
          registry.error.code === 'registry_access_denied'
            ? 'Access to the account registry was denied. '
            : 'Could not load the registry. '}
          {registry.error.message}
        </p>
      ) : filtered.length === 0 ? (
        <p className="rounded-[14px] border border-hairline px-4 py-6 text-center text-sm text-muted">
          {organisations.length === 0
            ? 'No organisations in the registry yet.'
            : 'No accounts match your search or filters.'}
        </p>
      ) : (
        <VirtualList
          items={filtered}
          getKey={(org) => org.org_id}
          estimateSize={120}
          className="max-h-[520px] rounded-[14px] border border-hairline"
          label="Organisations"
          renderItem={(org) => (
            <OrgCard
              org={org}
              expanded={expanded[org.org_id] ?? organisations.length <= EXPAND_ALL_UP_TO}
              selected={selectedSet}
              maxAccounts={maxAccounts}
              newIds={newIds}
              onToggleExpand={() =>
                setExpanded((e) => ({
                  ...e,
                  [org.org_id]: !(e[org.org_id] ?? organisations.length <= EXPAND_ALL_UP_TO),
                }))
              }
              onToggleAccount={(id) => draft.toggleAccount(id, maxAccounts)}
              onSelectAll={() => selectAll(org)}
              onClear={() => setAccounts(clearOrgSelection(draft.accountIds, org))}
            />
          )}
        />
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-muted">
            Customer name on the deck
          </span>
          <input
            value={customerName}
            onChange={(e) => draft.setCustomerName(e.target.value)}
            maxLength={MAX_CUSTOMER_NAME}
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
                draft.setPeriod(monthInputToStart(e.target.value) ?? '', draft.periodEnd)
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
                  monthInputToExclusiveEnd(e.target.value) ?? '',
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
          ? ` · max ${pluralize(health.data.max_accounts, 'account')}`
          : ''}
      </p>

      {softWarn && !blocker ? (
        <p className="text-sm text-chip-amber" role="status">
          Large selections take longer and cost more (Cost Explorer is billed per
          request).
        </p>
      ) : null}
      {formError ? (
        <p className="text-sm text-chip-red-text" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-hairline bg-white/95 px-4 py-3 backdrop-blur lg:left-56">
        <div className="mx-auto flex max-w-[1120px] flex-wrap items-center gap-3">
          <span className="text-sm text-navy-900" aria-live="polite">
            {`${pluralize(draft.accountIds.length, 'account')} · ${pluralize(orgCount, 'organisation')}`}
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
                aria-pressed={draft.reportType === t}
                className={`rounded-full px-3 py-1 text-xs font-semibold ${
                  draft.reportType === t ? 'bg-navy-900 text-white' : 'text-muted'
                }`}
                onClick={() => draft.setReportType(t)}
              >
                {t.toUpperCase()}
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
          {blocker ? (
            <p
              id="generate-reason"
              className="min-w-0 flex-1 text-xs text-chip-amber"
              role="status"
            >
              {blocker}
            </p>
          ) : null}
          <button
            type="button"
            disabled={Boolean(blocker) || mutation.isPending}
            aria-describedby={blocker ? 'generate-reason' : undefined}
            onClick={() => {
              setFormError('')
              setMgmtBanner(null)
              mutation.mutate()
            }}
            className="ml-auto rounded-[14px] bg-navy-900 px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
          >
            {mutation.isPending ? 'Starting…' : `Generate ${draft.reportType.toUpperCase()}`}
          </button>
        </div>
      </div>
    </div>
  )
}
