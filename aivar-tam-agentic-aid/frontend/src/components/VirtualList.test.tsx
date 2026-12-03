import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { VirtualList } from './VirtualList'

// jsdom has no layout: give every element a measurable height so the
// virtualiser sees a viewport and real row sizes.
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(100)
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(400)
})
afterEach(() => vi.restoreAllMocks())

const items = Array.from({ length: 200 }, (_, i) => ({ id: `row-${i}`, label: `Row ${i}` }))

describe('VirtualList', () => {
  it('renders only a window of rows, each tagged with data-index', () => {
    const { container } = render(
      <VirtualList
        items={items}
        getKey={(i) => i.id}
        estimateSize={50}
        overscan={2}
        renderItem={(i) => <div>{i.label}</div>}
      />,
    )
    const rows = [...container.querySelectorAll('[data-index]')]
    expect(rows.length).toBeGreaterThan(0)
    expect(rows.length).toBeLessThan(items.length)
    expect(rows.map((r) => r.getAttribute('data-index'))).toEqual(
      rows.map((_, i) => String(i)),
    )
    expect(screen.getByText('Row 0')).toBeInTheDocument()
    expect(screen.queryByText('Row 199')).not.toBeInTheDocument()
  })

  it('uses measured heights, not only the estimate, for the scroll height', () => {
    const { container } = render(
      <VirtualList
        items={items}
        getKey={(i) => i.id}
        estimateSize={50}
        overscan={2}
        renderItem={(i) => <div>{i.label}</div>}
      />,
    )
    const inner = container.querySelector('[data-testid="virtual-inner"]') as HTMLElement
    const total = parseInt(inner.style.height, 10)
    expect(total).toBeGreaterThan(50 * items.length)
  })

  it('renders nothing for an empty list without throwing', () => {
    const { container } = render(
      <VirtualList items={[]} getKey={() => 'x'} estimateSize={50} renderItem={() => null} />,
    )
    expect(container.querySelectorAll('[data-index]')).toHaveLength(0)
  })
})
