import { useVirtualizer } from '@tanstack/react-virtual'
import { useRef, type ReactNode } from 'react'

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
}: {
  items: T[]
  getKey: (item: T, index: number) => string
  estimateSize: number
  renderItem: (item: T, index: number) => ReactNode
  overscan?: number
  /** Sizing/border classes for the scroll container, e.g. `max-h-[520px]`. */
  className?: string
  label?: string
}) {
  const parentRef = useRef<HTMLDivElement>(null)
  // oxlint-disable-next-line react/incompatible-library -- TanStack Virtual returns unmemoisable functions; rows are rendered right here
  const virtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => estimateSize,
    getItemKey: (i) => getKey(items[i]!, i),
    overscan,
  })

  return (
    <div
      ref={parentRef}
      className={`overflow-auto ${className}`}
      role="list"
      aria-label={label}
    >
      <div
        data-testid="virtual-inner"
        style={{ height: virtualizer.getTotalSize(), position: 'relative' }}
      >
        {virtualizer.getVirtualItems().map((row) => (
          <div
            key={row.key}
            role="listitem"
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
