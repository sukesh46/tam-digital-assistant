import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/types'
import { bigOrg, registryFixture } from '../test/fixtures'
import { useDraft } from '../store/draft'

vi.mock('../api/client', () => ({
  getRegistry: vi.fn(),
  getPortfolio: vi.fn(),
  getHealth: vi.fn(),
  createJob: vi.fn(),
}))

import { createJob, getHealth, getPortfolio, getRegistry } from '../api/client'
import { NewReviewPage } from './NewReview'

const ACME_PROD = '444455556666'

function renderPage(client = newClient()) {
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <NewReviewPage />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  }
}
const newClient = () =>
  new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } })

const picker = () => screen.getByRole('combobox', { name: 'Search accounts' })
const openPicker = () => userEvent.click(picker())
const option = (name: RegExp | string) => screen.getByRole('option', { name })
const pick = async (name: RegExp | string) => {
  if (!screen.queryByRole('listbox')) await openPicker()
  await userEvent.click(option(name))
}
const optionNames = () =>
  screen.getAllByRole('option').map((o) => o.getAttribute('aria-label') || o.textContent)

beforeEach(() => {
  // jsdom has no layout; give the virtualiser a viewport and row heights.
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(100)
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(600)
  useDraft.getState().reset()
  vi.mocked(getRegistry).mockResolvedValue({ ...registryFixture(), _etag: '"3"' })
  vi.mocked(getHealth).mockResolvedValue({
    ok: true,
    model_id: 'm',
    region: 'r',
    max_accounts: 60,
  })
  vi.mocked(createJob).mockResolvedValue({ job_id: 'job-1' })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

async function loaded() {
  await screen.findByRole('combobox', { name: 'Search accounts' })
  await waitFor(() => expect(getHealth).toHaveBeenCalled())
  await act(async () => {})
}

describe('account picker', () => {
  it('opens a listbox with customers as headers and only recognised accounts', async () => {
    renderPage()
    await loaded()
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    await openPicker()
    expect(picker()).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('listbox')).toBeInTheDocument()
    expect(option(/^Acme Corp, 2 accounts/)).toBeInTheDocument()
    expect(option(/^Beta Ltd, 2 accounts/)).toBeInTheDocument()
    expect(option(/prod-api/)).toBeInTheDocument()
    // dev-api is unverified: hidden, not greyed out.
    expect(screen.queryByRole('option', { name: /dev-api/ })).not.toBeInTheDocument()
  })

  it('selects with a click, shows removable chips and keeps the sheet open', async () => {
    renderPage()
    await loaded()
    await pick(/prod-api/)
    expect(option(/prod-api/)).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('listbox')).toBeInTheDocument()
    const chips = screen.getByRole('list', { name: 'Selected accounts' })
    expect(within(chips).getByText('prod-api')).toBeInTheDocument()
    expect(screen.getByText('1 account selected')).toHaveAttribute('aria-live', 'polite')
    await userEvent.click(screen.getByRole('button', { name: 'Remove prod-api' }))
    expect(screen.queryByRole('list', { name: 'Selected accounts' })).not.toBeInTheDocument()
    expect(screen.getByText('0 accounts selected')).toBeInTheDocument()
  })

  it('searches account id, name, customer and environment instantly', async () => {
    renderPage()
    await loaded()
    await openPicker()
    await userEvent.type(picker(), 'beta')
    expect(optionNames()).toEqual([
      'Beta Ltd, 2 accounts',
      expect.stringContaining('beta-core'),
      expect.stringContaining('beta-data'),
    ])
    await userEvent.clear(picker())
    await userEvent.type(picker(), '666677778888')
    expect(screen.getAllByRole('option')).toHaveLength(2)
    expect(option(/stg-api/)).toBeInTheDocument()
    await userEvent.clear(picker())
    await userEvent.type(picker(), 'acme staging')
    expect(screen.getAllByRole('option')).toHaveLength(2)
    expect(option(/stg-api/)).toBeInTheDocument()
    await userEvent.clear(picker())
    await userEvent.type(picker(), 'zzz')
    expect(screen.getByText('No matching accounts')).toBeInTheDocument()
  })

  it('pins the management account first with a glyph, not a tag', async () => {
    const reg = registryFixture()
    reg.organisations[0]!.management_id = '666677778888' // stg-api
    vi.mocked(getRegistry).mockResolvedValue({ ...reg, _etag: '"3"' })
    renderPage()
    await loaded()
    await openPicker()
    const names = optionNames()
    expect(names[1]).toContain('stg-api')
    expect(names[1]).toContain('Management account')
    expect(names[2]).toContain('prod-api')
    expect(screen.queryByText(/^management$/i)).not.toBeInTheDocument()
  })

  it('surfaces recent accounts and their customer first', async () => {
    localStorage.setItem('aivar-tam-recent-accounts', JSON.stringify(['888899990000']))
    renderPage()
    await loaded()
    await openPicker()
    const names = optionNames()
    expect(names[0]).toMatch(/^Beta Ltd/)
    expect(names[1]).toContain('beta-data')
    expect(names[2]).toContain('beta-core')
  })

  it('supports keyboard use: type, arrows, Enter, Escape', async () => {
    renderPage()
    await loaded()
    await userEvent.click(picker())
    await userEvent.keyboard('beta')
    // First row is the customer header; move to beta-core and select it.
    expect(picker()).toHaveAttribute('aria-activedescendant', option(/^Beta Ltd/).id)
    await userEvent.keyboard('{ArrowDown}')
    expect(picker()).toHaveAttribute('aria-activedescendant', option(/beta-core/).id)
    await userEvent.keyboard('{Enter}')
    expect(useDraft.getState().accountIds).toEqual(['777788889999'])
    await userEvent.keyboard('{ArrowDown}{Enter}')
    expect(useDraft.getState().accountIds).toEqual(['777788889999', '888899990000'])
    await userEvent.keyboard('{ArrowUp}{ArrowUp}{ArrowUp}{ArrowUp}')
    expect(picker()).toHaveAttribute('aria-activedescendant', option(/^Beta Ltd/).id)
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(picker()).toHaveAttribute('aria-expanded', 'false')
  })

  it('selects all in a customer and clears them again', async () => {
    renderPage()
    await loaded()
    await openPicker()
    await userEvent.click(screen.getByRole('button', { name: 'Select all in Acme Corp' }))
    expect(useDraft.getState().accountIds).toEqual([ACME_PROD, '666677778888'])
    await userEvent.click(screen.getByRole('button', { name: 'Clear Acme Corp' }))
    expect(useDraft.getState().accountIds).toEqual([])
  })

  it('collapses a customer section from its header', async () => {
    renderPage()
    await loaded()
    await openPicker()
    await userEvent.click(option(/^Acme Corp/))
    expect(screen.queryByRole('option', { name: /prod-api/ })).not.toBeInTheDocument()
    expect(option(/^Acme Corp.*collapsed/)).toBeInTheDocument()
    await userEvent.click(option(/^Acme Corp/))
    expect(option(/prod-api/)).toBeInTheDocument()
  })

  it('windows the rows of a very large registry', async () => {
    vi.mocked(getRegistry).mockResolvedValue({ ...bigOrg(250), _etag: '"1"' })
    renderPage()
    await loaded()
    await openPicker()
    const options = screen.getAllByRole('option')
    expect(options.length).toBeGreaterThan(1)
    expect(options.length).toBeLessThan(100)
  })
})

describe('New review', () => {
  it('reads the report type as a segmented control and posts it', async () => {
    renderPage()
    await loaded()
    const qbr = screen.getByRole('radio', { name: 'QBR' })
    const sbr = screen.getByRole('radio', { name: 'SBR' })
    expect(sbr).toBeChecked()
    await userEvent.click(qbr)
    expect(qbr).toBeChecked()
    await pick(/prod-api/)
    await userEvent.click(screen.getByRole('button', { name: 'Start review' }))
    await waitFor(() => expect(createJob).toHaveBeenCalledTimes(1))
    expect(vi.mocked(createJob).mock.calls[0]![0]).toMatchObject({
      report_type: 'qbr',
      customer_id: 'acme',
      member_account_ids: [ACME_PROD],
    })
    expect(vi.mocked(createJob).mock.calls[0]![0].requested_by).toBeUndefined()
    expect(JSON.parse(localStorage.getItem('aivar-tam-recent-accounts')!)).toEqual([ACME_PROD])
  })

  it('notes when the selection spans customers', async () => {
    renderPage()
    await loaded()
    await pick(/prod-api/)
    expect(screen.queryByText(/spans customers/i)).not.toBeInTheDocument()
    await pick(/beta-core/)
    expect(screen.getByText(/spans customers/i)).toBeInTheDocument()
  })

  it('offers the management switch only for one customer with a verified management account', async () => {
    renderPage()
    await loaded()
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
    await pick(/prod-api/)
    const sw = screen.getByRole('switch', { name: /management account/i })
    expect(sw).not.toBeChecked()
    await userEvent.click(sw)
    await userEvent.click(screen.getByRole('button', { name: 'Start review' }))
    await waitFor(() => expect(createJob).toHaveBeenCalled())
    expect(vi.mocked(createJob).mock.calls[0]![0]).toMatchObject({
      use_management: true,
      management_id: '111122223333',
    })
    await pick(/beta-core/)
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
  })

  it('disables Start over the limit and explains why', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      ok: true,
      model_id: 'm',
      region: 'r',
      max_accounts: 2,
    })
    useDraft.setState({ accountIds: [ACME_PROD, '666677778888', '777788889999'] })
    renderPage()
    await loaded()
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Start review' })).toBeDisabled(),
    )
    const reason = await screen.findByText(/above the limit of 2 accounts/i)
    expect(screen.getByRole('button', { name: 'Start review' })).toHaveAttribute(
      'aria-describedby',
      reason.id,
    )
  })

  it('stops adding at the limit and says so', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      ok: true,
      model_id: 'm',
      region: 'r',
      max_accounts: 1,
    })
    renderPage()
    await loaded()
    await pick(/prod-api/)
    await userEvent.click(option(/stg-api/))
    expect(useDraft.getState().accountIds).toEqual([ACME_PROD])
    expect(screen.getByText(/up to 1 account/i)).toBeInTheDocument()
  })

  it('caps Select all at the limit and tells the user', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      ok: true,
      model_id: 'm',
      region: 'r',
      max_accounts: 1,
    })
    renderPage()
    await loaded()
    await openPicker()
    await userEvent.click(screen.getByRole('button', { name: 'Select all in Acme Corp' }))
    expect(useDraft.getState().accountIds).toHaveLength(1)
    expect(screen.getByText(/only 1 of 2 accounts were added/i)).toBeInTheDocument()
  })

  it('follows the selection for the customer name without overwriting edits', async () => {
    renderPage()
    await loaded()
    const name = screen.getByLabelText(/customer name/i)
    expect(name).toHaveValue('')
    await pick(/prod-api/)
    expect(name).toHaveValue('Acme Corp')
    await pick(/beta-core/)
    expect(name).toHaveValue('Selected customers')
    await userEvent.clear(name)
    await userEvent.type(name, 'My Customer')
    await pick(/beta-data/)
    expect(name).toHaveValue('My Customer')
  })

  it('disables Start for a cleared period month with a reason', async () => {
    renderPage()
    await loaded()
    await pick(/prod-api/)
    await userEvent.clear(screen.getByLabelText('From'))
    expect(screen.getByRole('button', { name: 'Start review' })).toBeDisabled()
    expect(screen.getByText(/valid review period/i)).toBeInTheDocument()
  })

  it('has no helper copy or model footer', async () => {
    renderPage()
    await loaded()
    expect(screen.queryByText(/^Model /)).not.toBeInTheDocument()
    expect(screen.queryByText(/tick the/i)).not.toBeInTheDocument()
  })

  describe('management_is_member', () => {
    it('shows the banner with a one-click fix that enables the management switch', async () => {
      vi.mocked(createJob).mockRejectedValue(
        new ApiError('management account is a member', {
          status: 400,
          code: 'management_is_member',
          offending_ids: [ACME_PROD, '111122223333'],
        }),
      )
      renderPage()
      await loaded()
      await pick(/prod-api/)
      await userEvent.click(screen.getByRole('button', { name: 'Start review' }))
      expect(await screen.findByText(/is a member account/i)).toHaveTextContent(
        `Account ${ACME_PROD} is a member account. Its management account is 111122223333.`,
      )
      const fix = screen.getByRole('button', { name: 'Use 111122223333 instead' })
      const toggle = screen.getByRole('switch', { name: /management account/i })
      expect(toggle).not.toBeChecked()
      await userEvent.click(fix)
      expect(toggle).toBeChecked()
      expect(screen.queryByText(/is a member account/i)).not.toBeInTheDocument()
    })

    it('offers no one-click fix when the suggestion is not the customer management account', async () => {
      vi.mocked(createJob).mockRejectedValue(
        new ApiError('x', {
          status: 400,
          code: 'management_is_member',
          offending_ids: [ACME_PROD, '000000000001'],
        }),
      )
      renderPage()
      await loaded()
      await pick(/prod-api/)
      await userEvent.click(screen.getByRole('button', { name: 'Start review' }))
      expect(await screen.findByText(/is a member account/i)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /instead/ })).not.toBeInTheDocument()
    })
  })

  describe('registry loading', () => {
    it('surfaces registry_access_denied and does not fall back to /portfolio', async () => {
      vi.mocked(getRegistry).mockRejectedValue(
        new ApiError('No access to the registry', {
          status: 403,
          code: 'registry_access_denied',
        }),
      )
      renderPage()
      expect(await screen.findByRole('alert')).toHaveTextContent(
        /No access to the registry/,
      )
      expect(getPortfolio).not.toHaveBeenCalled()
    })

    it('keeps the list when a poll returns 304 and sends the last ETag', async () => {
      const { client } = renderPage()
      await loaded()
      vi.mocked(getRegistry).mockResolvedValueOnce({ _notModified: true })
      await act(() => client.refetchQueries({ queryKey: ['registry'] }))
      expect(vi.mocked(getRegistry).mock.calls.at(-1)![1]).toBe('"3"')
      await openPicker()
      expect(option(/^Acme Corp/)).toBeInTheDocument()
      expect(option(/^Beta Ltd/)).toBeInTheDocument()
    })

    it('prunes the selection and toasts when the registry becomes empty', async () => {
      const { client } = renderPage()
      await loaded()
      await pick(/prod-api/)
      vi.mocked(getRegistry).mockResolvedValueOnce({
        version: 4,
        organisations: [],
        _etag: '"4"',
      })
      await act(() => client.refetchQueries({ queryKey: ['registry'] }))
      await waitFor(() => expect(useDraft.getState().accountIds).toEqual([]))
      expect(
        screen.getByText(/1 selected account was removed from the registry/i),
      ).toBeInTheDocument()
      await userEvent.click(screen.getByRole('button', { name: /dismiss/i }))
      expect(screen.queryByText(/was removed from the registry/i)).not.toBeInTheDocument()
    })

    it('drops a selected account that is no longer recognised', async () => {
      useDraft.setState({ accountIds: ['555566667777'] }) // dev-api, unverified
      renderPage()
      await loaded()
      await waitFor(() => expect(useDraft.getState().accountIds).toEqual([]))
    })
  })
})
