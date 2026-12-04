import { useVirtualizer } from '@tanstack/react-virtual'
import { useEffect, useRef, type HTMLAttributes, type ReactNode } from 'react'

/**
 * Windowed list with dynamic row heights: every row is measured
 * (`measureElement` + `data-index`), so rows of different or changing height
 * (e.g. an expanding organisation card) never overlap and the scroll height is
 * correct. `estimateSize` is only the first guess for rows not yet measured.
 */
export function VirtualList<T>({
  items,
  getKey,
  estimateSize,
  renderItem,
  overscan = 4,
  className = '',
  label,
  role = 'list',
  itemRole = 'listitem',
  listProps,
  scrollToIndex,
}: {
  items: T[]
  getKey: (item: T, index: number) => string
  estimateSize: number
  renderItem: (item: T, index: number) => ReactNode
  overscan?: number
  /** Sizing/border classes for the scroll container, e.g. `max-h-[520px]`. */
  className?: string
  label?: string
  /** Container role (default `list`; `listbox` for pickers). */
  role?: string
  /** Role of each row wrapper (default `listitem`; `none` when rows carry their own role). */
  itemRole?: string
  listProps?: HTMLAttributes<HTMLDivElement>
  /** Scrolls this row into view when it changes (no-op when already visible). */
  scrollToIndex?: number
}) {
  const count = items.length
  const parentRef = useRef<HTMLDivElement>(null)
  // oxlint-disable-next-line react/incompatible-library -- TanStack Virtual returns unmemoisable functions; rows are rendered right here
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => estimateSize,
    getItemKey: (i) => getKey(items[i]!, i),
    overscan,
  })

  useEffect(() => {
    if (scrollToIndex !== undefined && scrollToIndex >= 0 && scrollToIndex < count) {
      virtualizer.scrollToIndex(scrollToIndex, { align: 'auto' })
    }
  }, [scrollToIndex, count, virtualizer])

  return (
    <div
      {...listProps}
      ref={parentRef}
      className={`overflow-auto ${className}`}
      role={role}
      aria-label={label}
    >
      <div
        data-testid="virtual-inner"
        style={{ height: virtualizer.getTotalSize(), position: 'relative' }}
      >
        {virtualizer.getVirtualItems().map((row) => (
          <div
            key={row.key}
            role={itemRole}
            data-index={row.index}
            ref={virtualizer.measureElement}
            style={{
              position: 'absolute',
              top: 0,
              left: 0,
              width: '100%',
              transform: `translateY(${row.start}px)`,
            }}
          >
            {renderItem(items[row.index]!, row.index)}
          </div>
        ))}
      </div>
    </div>
  )
}
