import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SourceDoughnut } from './SourceDoughnut'

describe('SourceDoughnut', () => {
  it('gives the chart a text alternative with the counts', () => {
    render(
      <SourceDoughnut
        sources={{
          cost: { status: 'ok' },
          support: { status: 'insufficient' },
          security: { status: 'denied' },
        }}
      />,
    )
    const img = screen.getByRole('img')
    expect(img).toHaveAccessibleName(
      'Source status: 1 collected, 0 partial, 1 limited, 1 error, 0 other',
    )
    expect(screen.getByText('collected: 1')).toBeInTheDocument()
  })

  it('does not use hard-coded hex colours', () => {
    const { container } = render(<SourceDoughnut sources={{ cost: { status: 'ok' } }} />)
    expect(container.innerHTML).not.toMatch(/#[0-9a-fA-F]{3,6}/)
  })
})
