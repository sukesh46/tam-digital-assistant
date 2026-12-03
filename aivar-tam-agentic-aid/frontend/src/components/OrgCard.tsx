import { ChevronDown, Clock, Copy, Landmark, ShieldAlert, ShieldCheck } from 'lucide-react'
import type { RegistryAccount, RegistryOrganisation } from '../api/types'
import { formatDate, pluralize } from '../lib/format'
import { registryStatusChip } from '../lib/labels'
import { shouldVirtualiseAccounts } from '../lib/virtual'
import { StatusChip } from './StatusChip'
import { VirtualList } from './VirtualList'

function copyText(text: string) {
  void navigator.clipboard?.writeText(text)
}

export function OrgCard({
  org,
  expanded,
  selected,
  maxAccounts,
  newIds,
  onToggleExpand,
  onToggleAccount,
  onSelectAll,
  onClear,
}: {
  org: RegistryOrganisation
  expanded: boolean
  selected: ReadonlySet<string>
  maxAccounts: number
  newIds: ReadonlySet<string>
  onToggleExpand: () => void
  onToggleAccount: (id: string) => void
  onSelectAll: () => void
  onClear: () => void
}) {
  const selectedInOrg = org.accounts.filter((a) => selected.has(a.account_id)).length
  const status = registryStatusChip(org.management_status)
  const StatusIcon = org.management_status === 'verified' ? ShieldCheck : ShieldAlert
  const atCap = selected.size >= maxAccounts

  const renderRow = (acct: RegistryAccount) => (
    <AccountRow
      acct={acct}
      checked={selected.has(acct.account_id)}
      disabled={atCap && !selected.has(acct.account_id)}
      isNew={newIds.has(acct.account_id)}
      onToggle={() => onToggleAccount(acct.account_id)}
    />
  )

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
            aria-hidden
            className={`transition ${expanded ? 'rotate-0' : '-rotate-90'}`}
          />
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-navy-900">{org.display_name}</h3>
            <StatusChip
              label={`${pluralize(org.accounts.length, 'account')} · ${selectedInOrg} selected`}
              tone="blue"
            />
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <span className="inline-flex items-center gap-1">
              <Landmark size={12} aria-hidden />
              {org.management_id ? (
                <>
                  <span className="font-mono">mgmt {org.management_id}</span>
                  <button
                    type="button"
                    className="rounded p-0.5 hover:bg-navy-50"
                    aria-label="Copy management account ID"
                    onClick={() => copyText(org.management_id!)}
                  >
                    <Copy size={12} aria-hidden />
                  </button>
                </>
              ) : (
                'No management account'
              )}
            </span>
            <StatusChip
              label={status.label}
              tone={status.tone}
              icon={<StatusIcon size={12} />}
            />
            <span className="inline-flex items-center gap-1">
              <Clock size={12} aria-hidden />
              {org.verified_at ? (
                <time dateTime={org.verified_at}>Verified {formatDate(org.verified_at)}</time>
              ) : (
                'Never verified'
              )}
            </span>
          </div>
        </div>
        <button type="button" className="text-xs font-semibold text-navy-700" onClick={onSelectAll}>
          Select all
        </button>
        <button type="button" className="text-xs font-semibold text-muted" onClick={onClear}>
          Clear
        </button>
      </div>
      {expanded ? (
        shouldVirtualiseAccounts(org.accounts.length) ? (
          <VirtualList
            items={org.accounts}
            getKey={(a) => a.account_id}
            estimateSize={56}
            overscan={6}
            className="max-h-[336px] border-t border-hairline"
            label={`${org.display_name} accounts`}
            renderItem={renderRow}
          />
        ) : (
          <div role="list" aria-label={`${org.display_name} accounts`}>
            {org.accounts.map((acct) => (
              <div key={acct.account_id} role="listitem">
                {renderRow(acct)}
              </div>
            ))}
          </div>
        )
      ) : null}
    </section>
  )
}

function AccountRow({
  acct,
  checked,
  disabled,
  isNew,
  onToggle,
}: {
  acct: RegistryAccount
  checked: boolean
  disabled: boolean
  isNew: boolean
  onToggle: () => void
}) {
  const status = registryStatusChip(acct.status)
  return (
    <div
      data-account-row
      className={`flex items-center gap-3 border-t border-hairline px-4 py-2.5 ${
        checked ? 'bg-navy-900 text-white' : ''
      }`}
    >
      <input
        type="checkbox"
        checked={checked}
        onChange={onToggle}
        className="h-4 w-4 accent-navy-900"
        aria-label={`Select ${acct.name || acct.account_id}`}
        disabled={disabled}
      />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`text-sm font-medium ${checked ? 'text-white' : 'text-ink'}`}>
            {acct.name || acct.account_id}
          </span>
          {isNew ? (
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                checked ? 'bg-white text-navy-900' : 'bg-navy-900 text-white'
              }`}
            >
              New
            </span>
          ) : null}
        </div>
        <div className={`font-mono text-xs ${checked ? 'text-navy-100' : 'text-muted'}`}>
          {acct.account_id}
          <button
            type="button"
            className="ml-2 inline-flex rounded p-0.5 hover:bg-white/10"
            aria-label={`Copy account ID ${acct.account_id}`}
            onClick={() => copyText(acct.account_id)}
          >
            <Copy size={12} aria-hidden />
          </button>
        </div>
      </div>
      <StatusChip label={status.label} tone={status.tone} />
      {acct.environment ? (
        <StatusChip label={acct.environment} tone={checked ? 'blue' : 'grey'} />
      ) : null}
    </div>
  )
}
