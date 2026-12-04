import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { createJob, getHealth } from '../api/client'
import { loadRegistry } from '../api/registry'
import { ApiError, type RegistryResponse } from '../api/types'
import { AccountPicker } from '../components/AccountPicker'
import { Toast } from '../components/Toast'
import { suggestedCustomerName } from '../lib/customerName'
import { pluralize } from '../lib/format'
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
import { recognisedOrganisations } from '../lib/picker'
import { loadRecent, rememberRecent } from '../lib/recentAccounts'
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
import { useDraft } from '../store/draft'

const REGISTRY_KEY = ['registry']
const EMPTY_ORGS: RegistryResponse['organisations'] = []

const FIELD_LABEL = 'text-xs font-medium text-muted'
const FIELD_INPUT =
  'mt-1.5 h-11 w-full rounded-xl border border-navy-900/15 bg-white/70 px-3 text-sm text-navy-900 outline-none transition focus:border-navy-900/40 focus:bg-white'

export function NewReviewPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const draft = useDraft()
  const setAccounts = useDraft((s) => s.setAccounts)
  const setNotice = useDraft((s) => s.setNotice)
  const toast = draft.notice
  const [formError, setFormError] = useState('')
  const [mgmtBanner, setMgmtBanner] = useState<MgmtBanner | null>(null)
  const [recent] = useState(loadRecent)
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
  const recognised = useMemo(() => recognisedOrganisations(organisations), [organisations])
  const maxAccounts = health.data?.max_accounts || 60

  // Drop selected accounts that left the registry or are no longer recognised.
  useEffect(() => {
    if (!registryData) return
    const { next, removed } = pruneRemovedAccounts(
      useDraft.getState().accountIds,
      recognisedOrganisations(registryData.organisations),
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
      rememberRecent(draft.accountIds)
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

  const startReview = () => {
    setFormError('')
    setMgmtBanner(null)
    mutation.mutate()
  }

  return (
    <section className="glass space-y-7 rounded-[28px] p-6 sm:p-9">
      <h1 className="text-[28px] font-semibold tracking-tight text-navy-900">
        New review
      </h1>

      {toast ? <Toast message={toast} onDismiss={dismissToast} /> : null}

      {registry.isLoading ? (
        <div className="shimmer h-12 rounded-2xl" aria-busy="true" />
      ) : registry.isError ? (
        <p className="text-sm text-chip-red-text" role="alert">
          {registry.error instanceof ApiError &&
          registry.error.code === 'registry_access_denied'
            ? 'Access to the account registry was denied. '
            : 'Could not load the registry. '}
          {registry.error.message}
        </p>
      ) : (
        <AccountPicker
          organisations={recognised}
          selected={draft.accountIds}
          recent={recent}
          maxAccounts={maxAccounts}
          onToggle={(id) => {
            if (!selectedSet.has(id) && draft.accountIds.length >= maxAccounts) {
              setNotice(`You can include up to ${pluralize(maxAccounts, 'account')}.`)
              return
            }
            draft.toggleAccount(id, maxAccounts)
          }}
          onSelectAll={selectAll}
          onClear={(org) => setAccounts(clearOrgSelection(draft.accountIds, org))}
        />
      )}

      {mgmtBanner ? (
        <div
          className="rounded-2xl border border-chip-amber-border bg-chip-amber-bg px-4 py-3 text-sm text-ink"
          role="status"
        >
          <p>
            Account {mgmtBanner.member} is a member account.
            {mgmtBanner.suggested
              ? ` Its management account is ${mgmtBanner.suggested}.`
              : ''}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            {canUseSuggested(mgmtBanner, selectedOrg) ? (
              <button
                type="button"
                className="rounded-full bg-white px-3 py-1.5 text-xs font-semibold text-navy-700 shadow-sm"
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

      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-5">
        <fieldset>
          <legend className="sr-only">Report type</legend>
          <div className="inline-flex rounded-full bg-navy-900/[0.07] p-1">
            {(['qbr', 'sbr'] as const).map((t) => (
              <label key={t} className="cursor-pointer">
                <input
                  type="radio"
                  name="report-type"
                  value={t}
                  checked={draft.reportType === t}
                  onChange={() => draft.setReportType(t)}
                  className="peer sr-only"
                />
                <span className="block rounded-full px-6 py-2 text-sm font-semibold text-navy-700 transition peer-checked:bg-navy-900 peer-checked:text-white peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-navy-700">
                  {t.toUpperCase()}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className={FIELD_LABEL}>From</span>
            <input
              type="month"
              value={monthInputValue(draft.periodStart)}
              onChange={(e) =>
                draft.setPeriod(monthInputToStart(e.target.value) ?? '', draft.periodEnd)
              }
              className={FIELD_INPUT}
            />
          </label>
          <label className="block">
            <span className={FIELD_LABEL}>To</span>
            <input
              type="month"
              value={exclusiveEndToMonthInput(draft.periodEnd)}
              onChange={(e) =>
                draft.setPeriod(
                  draft.periodStart,
                  monthInputToExclusiveEnd(e.target.value) ?? '',
                )
              }
              className={FIELD_INPUT}
            />
          </label>
        </div>
      </div>

      <label className="block">
        <span className={FIELD_LABEL}>Customer name</span>
        <input
          value={customerName}
          onChange={(e) => draft.setCustomerName(e.target.value)}
          maxLength={MAX_CUSTOMER_NAME}
          className={FIELD_INPUT}
        />
      </label>

      {mode.qualifies ? (
        <label className="flex cursor-pointer items-center justify-between gap-4 text-sm text-navy-900">
          Use the management account for cost data
          <input
            type="checkbox"
            role="switch"
            checked={draft.useManagement}
            onChange={(e) => draft.setUseManagement(e.target.checked)}
            className="relative h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-navy-900/20 transition checked:bg-navy-900 after:absolute after:left-0.5 after:top-0.5 after:h-5 after:w-5 after:rounded-full after:bg-white after:shadow after:transition-transform after:content-[''] checked:after:translate-x-5"
          />
        </label>
      ) : null}

      {spansOrgs && draft.accountIds.length > 0 ? (
        <p className="text-sm text-muted" role="status">
          This selection spans customers, so cost is collected per account.
        </p>
      ) : null}
      {softWarn && !blocker ? (
        <p className="text-sm text-amber-text" role="status">
          Large selections take longer.
        </p>
      ) : null}
      {formError ? (
        <p className="text-sm text-chip-red-text" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="flex flex-col gap-3 pt-1 sm:flex-row sm:items-center sm:justify-end">
        {blocker ? (
          <p id="generate-reason" className="text-sm text-muted sm:mr-auto" role="status">
            {blocker}
          </p>
        ) : null}
        <button
          type="button"
          disabled={Boolean(blocker) || mutation.isPending}
          aria-describedby={blocker ? 'generate-reason' : undefined}
          onClick={startReview}
          className="h-12 rounded-full bg-navy-900 px-8 text-[15px] font-semibold text-white shadow-[0_8px_24px_rgba(15,31,56,0.25)] transition hover:bg-navy-700 disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none"
        >
          {mutation.isPending ? 'Starting…' : 'Start review'}
        </button>
      </div>
    </section>
  )
}
