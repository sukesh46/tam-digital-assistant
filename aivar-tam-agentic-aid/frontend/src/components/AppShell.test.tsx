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
  it('does not auto-save a default requested_by', () => {
    renderShell()
    expect(localStorage.length).toBe(0)
    expect(screen.getByLabelText('Requested by')).toHaveValue('')
  })

  it('stores a sanitised name once the user types one', async () => {
    renderShell()
    await userEvent.type(screen.getByLabelText('Requested by'), 'Ada Lovelace')
    expect(localStorage.getItem('aivar-tam-requested-by')).toBe('Ada Lovelace')
  })

  it('has the product name and a way back to past reviews, and no tooltip text', () => {
    renderShell()
    expect(screen.getByRole('link', { name: 'Aivar TAM' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('link', { name: 'Past reviews' })).toHaveAttribute(
      'href',
      '/results',
    )
    expect(screen.getByLabelText('Requested by')).not.toHaveAttribute('title')
  })
})
