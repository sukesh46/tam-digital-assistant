import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { emptyFilters, type RegistryFilters } from '../lib/filter'
import { FilterPopover } from './FilterPopover'

const options = {
  orgs: [
    { org_id: 'acme', display_name: 'Acme' },
    { org_id: 'beta', display_name: 'Beta' },
  ],
  statuses: ['verified', 'unverified'],
  environments: ['dev', 'prod'],
}

function Harness({ onChange }: { onChange?: (f: RegistryFilters) => void }) {
  const [f, setF] = useState(emptyFilters())
  return (
    <div>
      <button type="button">outside</button>
      <FilterPopover
        filters={f}
        options={options}
        onChange={(n) => {
          setF(n)
          onChange?.(n)
        }}
      />
    </div>
  )
}

describe('FilterPopover', () => {
  it('exposes aria-haspopup / aria-expanded and toggles', async () => {
    render(<Harness />)
    const btn = screen.getByRole('button', { name: /filter/i })
    expect(btn).toHaveAttribute('aria-haspopup', 'dialog')
    expect(btn).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(btn)
    expect(btn).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('offers status, environment and organisation filters', async () => {
    const seen: RegistryFilters[] = []
    render(<Harness onChange={(f) => seen.push(f)} />)
    await userEvent.click(screen.getByRole('button', { name: /filter/i }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'verified' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'prod' }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'Beta' }))
    expect(seen.at(-1)).toEqual({
      query: '',
      statuses: ['verified'],
      environments: ['prod'],
      orgIds: ['beta'],
    })
  })

  it('closes on Escape and returns focus to the trigger', async () => {
    render(<Harness />)
    const btn = screen.getByRole('button', { name: /filter/i })
    await userEvent.click(btn)
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(btn).toHaveFocus()
  })

  it('closes on outside click', async () => {
    render(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: /filter/i }))
    await userEvent.click(screen.getByRole('button', { name: 'outside' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('shows how many filters are active', async () => {
    render(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: /filter/i }))
    await userEvent.click(screen.getByRole('checkbox', { name: 'dev' }))
    expect(screen.getByRole('button', { name: /filter \(1\)/i })).toBeInTheDocument()
  })
})
