import { Check, ChevronDown, ChevronRight, Landmark, Search, X } from 'lucide-react'
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
} from 'react'
import { buildPickerRows, type PickerRow } from '../lib/picker'
import type { RegistryOrganisation } from '../lib/registryTypes'
import { VirtualList } from './VirtualList'

/** Up to this many customers start expanded; more start collapsed. */
const EXPAND_ALL_UP_TO = 5

export interface AccountPickerProps {
  organisations: RegistryOrganisation[]
  selected: string[]
  /** Account ids used before, most recent first. */
  recent: string[]
  maxAccounts: number
  onToggle: (accountId: string) => void
  /** `org` is clipped to the accounts listed under it. */
  onSelectAll: (org: RegistryOrganisation) => void
  onClear: (org: RegistryOrganisation) => void
}

export function AccountPicker({
  organisations,
  selected,
  recent,
  maxAccounts,
  onToggle,
  onSelectAll,
  onClear,
}: AccountPickerProps) {
  const uid = useId()
  const listId = `${uid}-list`
  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [collapsedMap, setCollapsedMap] = useState<Record<string, boolean>>({})

  const selectedSet = useMemo(() => new Set(selected), [selected])
  const atCap = selected.length >= maxAccounts
  const searching = query.trim().length > 0

  const defaultCollapsed = organisations.length > EXPAND_ALL_UP_TO
  const rows = useMemo(
    () =>
      buildPickerRows({
        organisations,
        query,
        collapsed: (id) => collapsedMap[id] ?? defaultCollapsed,
        selected: selectedSet,
        recent,
      }),
    [organisations, query, collapsedMap, defaultCollapsed, selectedSet, recent],
  )

  const names = useMemo(() => {
    const m = new Map<string, string>()
    for (const o of organisations) for (const a of o.accounts) m.set(a.account_id, a.name)
    return m
  }, [organisations])

  const activeIndex = rows.length ? Math.min(active, rows.length - 1) : -1

  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    return () => document.removeEventListener('pointerdown', onDown)
  }, [open])

  const toggleSection = (row: Extract<PickerRow, { kind: 'org' }>) =>
    setCollapsedMap((m) => ({ ...m, [row.org.org_id]: !row.collapsed }))

  const toggleAllIn = (row: Extract<PickerRow, { kind: 'org' }>) => {
    if (row.selected === row.org.accounts.length) onClear(row.org)
    else onSelectAll(row.org)
  }

  const activate = (row: PickerRow, shift = false) => {
    if (row.kind === 'account') onToggle(row.account.account_id)
    else if (shift || searching) toggleAllIn(row)
    else toggleSection(row)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape') {
      if (open) {
        e.preventDefault()
        setOpen(false)
      }
      return
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      if (!rows.length) return
      setActive(
        e.key === 'ArrowDown'
          ? Math.min(activeIndex + 1, rows.length - 1)
          : Math.max(activeIndex - 1, 0),
      )
      return
    }
    if (open && (e.key === 'Home' || e.key === 'End') && e.ctrlKey) {
      e.preventDefault()
      setActive(e.key === 'Home' ? 0 : rows.length - 1)
      return
    }
    if (e.key === 'Enter' && open && activeIndex >= 0) {
      e.preventDefault()
      activate(rows[activeIndex]!, e.shiftKey)
      return
    }
    if (e.key === 'Backspace' && !query && selected.length) {
      onToggle(selected[selected.length - 1]!)
    }
  }

  const keepFocus = (e: MouseEvent) => e.preventDefault()

  const empty = rows.length === 0

  return (
    <div
      ref={rootRef}
      className="relative"
      onBlur={(e) => {
        if (!rootRef.current?.contains(e.relatedTarget as Node | null)) setOpen(false)
      }}
    >
      <div className="relative">
        <Search
          size={18}
          aria-hidden
          className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-muted"
        />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-label="Search accounts"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && activeIndex >= 0 ? `${uid}-row-${activeIndex}` : undefined}
          autoComplete="off"
          spellCheck={false}
          value={query}
          placeholder="Search customers or accounts"
          onChange={(e) => {
            setQuery(e.target.value)
            setActive(0)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onClick={() => setOpen(true)}
          onKeyDown={onKeyDown}
          className="h-12 w-full rounded-2xl border border-navy-900/15 bg-white/70 pl-11 pr-4 text-[15px] text-navy-900 outline-none transition placeholder:text-muted focus:border-navy-900/40 focus:bg-white"
        />
      </div>

      {open ? (
        <div className="glass glass-sheet absolute inset-x-0 top-full z-20 mt-2 overflow-hidden rounded-2xl">
          {empty ? (
            <p className="px-4 py-6 text-center text-sm text-muted">
              {searching ? 'No matching accounts' : 'No accounts available'}
            </p>
          ) : null}
          <VirtualList
            items={rows}
            getKey={(r) => r.key}
            estimateSize={44}
            overscan={12}
            role="listbox"
            itemRole="none"
            label="Accounts"
            className={empty ? 'hidden' : 'max-h-[min(380px,55vh)] py-1'}
            scrollToIndex={activeIndex}
            listProps={{
              id: listId,
              'aria-multiselectable': true,
              onMouseDown: keepFocus,
            }}
            renderItem={(row, i) =>
              row.kind === 'org' ? (
                <OrgRow
                  id={`${uid}-row-${i}`}
                  row={row}
                  active={i === activeIndex}
                  searching={searching}
                  onActivate={() => {
                    setActive(i)
                    activate(row)
                  }}
                  onSelectAll={() => toggleAllIn(row)}
                />
              ) : (
                <AccountRow
                  id={`${uid}-row-${i}`}
                  row={row}
                  active={i === activeIndex}
                  selected={selectedSet.has(row.account.account_id)}
                  disabled={atCap && !selectedSet.has(row.account.account_id)}
                  onActivate={() => {
                    setActive(i)
                    onToggle(row.account.account_id)
                  }}
                />
              )
            }
          />
        </div>
      ) : null}

      {selected.length ? (
        <ul className="mt-3 flex flex-wrap gap-2" aria-label="Selected accounts">
          {selected.map((id) => {
            const label = names.get(id) || id
            return (
              <li
                key={id}
                className="inline-flex items-center gap-1 rounded-full bg-navy-900/[0.07] py-1 pl-3 pr-1 text-sm text-navy-900"
                title={id}
              >
                <span className="max-w-[12rem] truncate">{label}</span>
                <button
                  type="button"
                  aria-label={`Remove ${label}`}
                  onClick={() => onToggle(id)}
                  className="rounded-full p-1 text-navy-700 transition hover:bg-navy-900/10"
                >
                  <X size={14} aria-hidden />
                </button>
              </li>
            )
          })}
        </ul>
      ) : null}
      <p className="sr-only" aria-live="polite">
        {selected.length === 1 ? '1 account selected' : `${selected.length} accounts selected`}
      </p>
    </div>
  )
}

function OrgRow({
  id,
  row,
  active,
  searching,
  onActivate,
  onSelectAll,
}: {
  id: string
  row: Extract<PickerRow, { kind: 'org' }>
  active: boolean
  searching: boolean
  onActivate: () => void
  onSelectAll: () => void
}) {
  const total = row.org.accounts.length
  const all = row.selected === total
  const Chevron = row.collapsed ? ChevronRight : ChevronDown
  return (
    <div
      id={id}
      role="option"
      aria-selected={false}
      aria-label={`${row.org.display_name}, ${total} ${total === 1 ? 'account' : 'accounts'}${
        searching ? '' : row.collapsed ? ', collapsed' : ', expanded'
      }`}
      onClick={onActivate}
      className={`flex h-11 cursor-pointer items-center gap-2 px-4 ${
        active ? 'bg-navy-900/[0.06]' : ''
      }`}
    >
      {searching ? null : <Chevron size={16} aria-hidden className="shrink-0 text-muted" />}
      <span className="truncate text-[13px] font-semibold tracking-wide text-navy-900">
        {row.org.display_name}
      </span>
      <span className="text-xs text-muted tabular">{total}</span>
      <button
        type="button"
        tabIndex={-1}
        aria-label={`${all ? 'Clear' : 'Select all in'} ${row.org.display_name}`}
        onClick={(e) => {
          e.stopPropagation()
          onSelectAll()
        }}
        className="ml-auto rounded-full px-3 py-1 text-xs font-medium text-navy-700 transition hover:bg-navy-900/10"
      >
        {all ? 'Clear' : 'Select all'}
      </button>
    </div>
  )
}

function AccountRow({
  id,
  row,
  active,
  selected,
  disabled,
  onActivate,
}: {
  id: string
  row: Extract<PickerRow, { kind: 'account' }>
  active: boolean
  selected: boolean
  disabled: boolean
  onActivate: () => void
}) {
  const { account } = row
  return (
    <div
      id={id}
      role="option"
      aria-selected={selected}
      aria-disabled={disabled || undefined}
      onClick={onActivate}
      className={`flex h-11 cursor-pointer items-center gap-3 pl-6 pr-4 ${
        active ? 'bg-navy-900/[0.06]' : ''
      } ${disabled ? 'cursor-not-allowed opacity-50' : ''}`}
    >
      <span
        aria-hidden
        className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
          selected ? 'border-navy-900 bg-navy-900 text-white' : 'border-navy-900/25'
        }`}
      >
        {selected ? <Check size={12} strokeWidth={3} /> : null}
      </span>
      {row.management ? (
        <>
          <Landmark size={14} aria-hidden className="shrink-0 text-navy-700" />
          <span className="sr-only">Management account</span>
        </>
      ) : null}
      <span className="min-w-0 truncate text-sm font-medium text-navy-900">
        {account.name}
      </span>
      {account.environment ? (
        <span className="hidden shrink-0 text-xs text-muted sm:inline">
          {account.environment}
        </span>
      ) : null}
      <span className="ml-auto shrink-0 font-mono text-xs text-muted tabular">
        {account.account_id}
      </span>
    </div>
  )
}
