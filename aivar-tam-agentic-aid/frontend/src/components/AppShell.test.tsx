import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { AppShell } from './AppShell'

const renderShell = () =>
  render(
    <MemoryRouter>
      <AppShell />
    </MemoryRouter>,
  )

describe('AppShell', () => {
  it('does not auto-save a default requested_by and prompts for a name', () => {
    renderShell()
    expect(localStorage.length).toBe(0)
    const input = screen.getByLabelText('Requested by')
    expect(input).toHaveValue('')
    expect(screen.getByText(/set your name/i)).toBeInTheDocument()
  })

  it('stores a sanitised name once the user types one', async () => {
    renderShell()
    await userEvent.type(screen.getByLabelText('Requested by'), 'Ada Lovelace')
    expect(localStorage.getItem('aivar-tam-requested-by')).toBe('Ada Lovelace')
    expect(screen.queryByText(/set your name/i)).not.toBeInTheDocument()
  })

  it('shows an icon beside every navigation label', () => {
    const { container } = renderShell()
    const links = container.querySelectorAll('nav a')
    expect(links).toHaveLength(3)
    links.forEach((a) => expect(a.querySelector('svg')).not.toBeNull())
  })
})
