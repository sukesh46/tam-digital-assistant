import { Filter } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import type { FilterOptions, RegistryFilters } from '../lib/filter'

function toggle(list: string[], value: string, on: boolean): string[] {
  return on ? [...list, value] : list.filter((x) => x !== value)
}

export function FilterPopover({
  filters,
  options,
  onChange,
}: {
  filters: RegistryFilters
  options: FilterOptions
  onChange: (next: RegistryFilters) => void
}) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const panelId = useId()

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
        trigger.current?.focus()
      }
    }
    const onPointer = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onPointer)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('pointerdown', onPointer)
    }
  }, [open])

  const active =
    filters.statuses.length + filters.environments.length + filters.orgIds.length

  // Keep active values selectable even if the data no longer contains them.
  const union = (a: string[], b: string[]) => [...new Set([...a, ...b])]
  const statuses = union(options.statuses, filters.statuses)
  const environments = union(options.environments, filters.environments)
  const orgs = [
    ...options.orgs,
    ...filters.orgIds
      .filter((id) => !options.orgs.some((o) => o.org_id === id))
      .map((id) => ({ org_id: id, display_name: id })),
  ]

  return (
    <div className="relative" ref={root}>
      <button
        ref={trigger}
        type="button"
        className="inline-flex items-center gap-2 rounded-[14px] border border-hairline px-3 py-2 text-sm text-muted hover:text-navy-900"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls={open ? panelId : undefined}
      >
        <Filter size={14} aria-hidden /> Filter{active ? ` (${active})` : ''}
      </button>
      {open ? (
        <div
          id={panelId}
          role="dialog"
          aria-label="Filter accounts"
          className="absolute right-0 z-20 mt-2 max-h-80 w-60 overflow-auto rounded-[14px] border border-hairline bg-white p-3 shadow-lg"
        >
          <FilterGroup
            title="Status"
            values={statuses.map((v) => ({ value: v, label: v }))}
            selected={filters.statuses}
            onToggle={(v, on) =>
              onChange({ ...filters, statuses: toggle(filters.statuses, v, on) })
            }
          />
          {environments.length ? (
            <FilterGroup
              title="Environment"
              values={environments.map((v) => ({ value: v, label: v }))}
              selected={filters.environments}
              onToggle={(v, on) =>
                onChange({
                  ...filters,
                  environments: toggle(filters.environments, v, on),
                })
              }
            />
          ) : null}
          {orgs.length > 1 ? (
            <FilterGroup
              title="Organisation"
              values={orgs.map((o) => ({ value: o.org_id, label: o.display_name }))}
              selected={filters.orgIds}
              onToggle={(v, on) =>
                onChange({ ...filters, orgIds: toggle(filters.orgIds, v, on) })
              }
            />
          ) : null}
          {active ? (
            <button
              type="button"
              className="mt-3 text-xs font-semibold text-navy-700"
              onClick={() =>
                onChange({ ...filters, statuses: [], environments: [], orgIds: [] })
              }
            >
              Clear filters
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function FilterGroup({
  title,
  values,
  selected,
  onToggle,
}: {
  title: string
  values: { value: string; label: string }[]
  selected: string[]
  onToggle: (value: string, on: boolean) => void
}) {
  return (
    <fieldset className="mt-2 first:mt-0">
      <legend className="text-xs font-semibold text-muted">{title}</legend>
      {values.map((v) => (
        <label key={v.value} className="mt-1 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="accent-navy-900"
            checked={selected.includes(v.value)}
            onChange={(e) => onToggle(v.value, e.target.checked)}
          />
          {v.label}
        </label>
      ))}
    </fieldset>
  )
}
