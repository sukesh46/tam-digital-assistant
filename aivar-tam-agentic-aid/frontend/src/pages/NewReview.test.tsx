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

const select = (name: string) =>
  userEvent.click(screen.getByRole('checkbox', { name: `Select ${name}` }))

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
  await screen.findByText('Acme Corp')
}

describe('New Review', () => {
  it('updates the account and organisation counts when selecting', async () => {
    renderPage()
    await loaded()
    expect(screen.getByText('0 accounts · 0 organisations')).toBeInTheDocument()
    await select('prod-api')
    expect(screen.getByText('1 account · 1 organisation')).toBeInTheDocument()
    await select('beta-core')
    expect(screen.getByText('2 accounts · 2 organisations')).toBeInTheDocument()
  })

  it('announces counts politely', async () => {
    renderPage()
    await loaded()
    expect(screen.getByText('0 accounts · 0 organisations')).toHaveAttribute(
      'aria-live',
      'polite',
    )
  })

  it('renders selected rows with the navy class', async () => {
    renderPage()
    await loaded()
    await select('prod-api')
    const row = screen.getByRole('checkbox', { name: 'Select prod-api' }).closest<HTMLElement>('[data-account-row]')!
    expect(row).toHaveClass('bg-navy-900')
    expect(row).toHaveClass('text-white')
    const other = screen.getByRole('checkbox', { name: 'Select dev-api' }).closest<HTMLElement>('[data-account-row]')!
    expect(other).not.toHaveClass('bg-navy-900')
  })

  it('shows account status as a labelled chip', async () => {
    renderPage()
    await loaded()
    const row = screen.getByRole('checkbox', { name: 'Select dev-api' }).closest<HTMLElement>('[data-account-row]')!
    expect(within(row).getByText('Unverified')).toBeInTheDocument()
  })

  it('SBR|QBR toggle changes the POST payload report_type and exposes aria-pressed', async () => {
    renderPage()
    await loaded()
    const sbr = screen.getByRole('button', { name: 'SBR' })
    const qbr = screen.getByRole('button', { name: 'QBR' })
    expect(sbr).toHaveAttribute('aria-pressed', 'true')
    expect(qbr).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(qbr)
    expect(qbr).toHaveAttribute('aria-pressed', 'true')
    await select('prod-api')
    await userEvent.click(screen.getByRole('button', { name: 'Generate QBR' }))
    await waitFor(() => expect(createJob).toHaveBeenCalledTimes(1))
    expect(vi.mocked(createJob).mock.calls[0]![0]).toMatchObject({
      report_type: 'qbr',
      customer_id: 'acme',
      member_account_ids: [ACME_PROD],
    })
    expect(vi.mocked(createJob).mock.calls[0]![0].requested_by).toBeUndefined()
  })

  it('shows the cross-organisation banner when the selection spans organisations', async () => {
    renderPage()
    await loaded()
    await select('prod-api')
    expect(screen.queryByText(/spans organisations/i)).not.toBeInTheDocument()
    await select('beta-core')
    expect(screen.getByText(/spans organisations/i)).toBeInTheDocument()
  })

  it('disables Generate over the limit and explains why', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      ok: true,
      model_id: 'm',
      region: 'r',
      max_accounts: 2,
    })
    useDraft.setState({ accountIds: [ACME_PROD, '555566667777', '666677778888'] })
    renderPage()
    await loaded()
    await waitFor(() =>
      expect(screen.getByRole('button', { name: /Generate/ })).toBeDisabled(),
    )
    const reason = await screen.findByText(/above the limit of 2 accounts/i)
    expect(screen.getByRole('button', { name: /Generate/ })).toHaveAttribute(
      'aria-describedby',
      reason.id,
    )
  })

  it('shows the live result count while searching', async () => {
    renderPage()
    await loaded()
    expect(screen.getByText('5 results')).toBeInTheDocument()
    await userEvent.type(screen.getByRole('searchbox', { name: /search accounts/i }), 'beta')
    expect(await screen.findByText('2 results for “beta”')).toBeInTheDocument()
  })

  it('follows the selection for the customer name without overwriting edits', async () => {
    renderPage()
    await loaded()
    const name = screen.getByLabelText(/customer name/i)
    expect(name).toHaveValue('')
    await select('prod-api')
    expect(name).toHaveValue('Acme Corp')
    await select('beta-core')
    expect(name).toHaveValue('Selected customers')
    await userEvent.clear(name)
    await userEvent.type(name, 'My Customer')
    await select('beta-data')
    expect(name).toHaveValue('My Customer')
  })

  it('disables Generate for a cleared period month with a reason', async () => {
    renderPage()
    await loaded()
    await select('prod-api')
    await userEvent.clear(screen.getByLabelText(/period start/i))
    expect(screen.getByRole('button', { name: /Generate/ })).toBeDisabled()
    expect(screen.getByText(/valid review period/i)).toBeInTheDocument()
  })

  it('caps Select all and tells the user', async () => {
    vi.mocked(getHealth).mockResolvedValue({
      ok: true,
      model_id: 'm',
      region: 'r',
      max_accounts: 2,
    })
    renderPage()
    await loaded()
    await waitFor(() => expect(screen.getByText(/max 2 accounts/i)).toBeInTheDocument())
    const acme = screen.getByRole('heading', { name: 'Acme Corp' }).closest<HTMLElement>('section')!
    await userEvent.click(within(acme).getByRole('button', { name: 'Select all' }))
    expect(screen.getByText('2 accounts · 1 organisation')).toBeInTheDocument()
    expect(screen.getByText(/only 2 of 3 accounts were added; the limit is 2 accounts/i)).toBeInTheDocument()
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
      await select('prod-api')
      await userEvent.click(screen.getByRole('button', { name: 'Generate SBR' }))
      expect(await screen.findByText(/is a member account/i)).toHaveTextContent(
        `Account ${ACME_PROD} is a member account. Its management account is 111122223333.`,
      )
      const fix = screen.getByRole('button', { name: 'Use 111122223333 instead' })
      const toggle = screen.getByRole('checkbox', { name: /use management account/i })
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
      await select('prod-api')
      await userEvent.click(screen.getByRole('button', { name: 'Generate SBR' }))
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
      expect(screen.getByText('Acme Corp')).toBeInTheDocument()
      expect(screen.getByText('Beta Ltd')).toBeInTheDocument()
    })

    it('prunes the selection and toasts when the registry becomes empty', async () => {
      const { client } = renderPage()
      await loaded()
      await select('prod-api')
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
  })

  describe('New pill', () => {
    it('marks accounts added since the last visit', async () => {
      localStorage.setItem(
        'aivar-tam-registry-seen',
        JSON.stringify({
          version: 2,
          ids: ['444455556666', '666677778888', '777788889999', '888899990000'],
        }),
      )
      renderPage()
      await loaded()
      const row = screen.getByRole('checkbox', { name: 'Select dev-api' }).closest<HTMLElement>('[data-account-row]')!
      expect(within(row).getByText('New')).toBeInTheDocument()
      const old = screen.getByRole('checkbox', { name: 'Select prod-api' }).closest<HTMLElement>('[data-account-row]')!
      expect(within(old).queryByText('New')).not.toBeInTheDocument()
    })

    it('shows no pills on the first visit and records what was seen on leaving', async () => {
      const { unmount } = renderPage()
      await loaded()
      expect(screen.queryByText('New')).not.toBeInTheDocument()
      unmount()
      expect(JSON.parse(localStorage.getItem('aivar-tam-registry-seen')!)).toMatchObject({
        version: 3,
      })
    })
  })

  describe('virtual list', () => {
    it('renders organisation rows with data-index and survives expand/collapse', async () => {
      const { container } = renderPage()
      await loaded()
      const rows = container.querySelectorAll('[data-index]')
      expect(rows.length).toBeGreaterThanOrEqual(2)
      expect([...rows].slice(0, 2).map((r) => r.getAttribute('data-index'))).toEqual(['0', '1'])
      const acme = screen.getByRole('heading', { name: 'Acme Corp' }).closest<HTMLElement>('section')!
      const toggle = within(acme).getByRole('button', { name: 'Collapse' })
      await userEvent.click(toggle)
      expect(screen.queryByRole('checkbox', { name: 'Select prod-api' })).not.toBeInTheDocument()
      await userEvent.click(within(acme).getByRole('button', { name: 'Expand' }))
      expect(screen.getByRole('checkbox', { name: 'Select prod-api' })).toBeInTheDocument()
    })

    it('windows the account rows of a very large organisation', async () => {
      vi.mocked(getRegistry).mockResolvedValue({ ...bigOrg(250), _etag: '"1"' })
      renderPage()
      await screen.findByText('Big Org')
      const boxes = screen.getAllByRole('checkbox', { name: /^Select acct-/ })
      expect(boxes.length).toBeGreaterThan(0)
      expect(boxes.length).toBeLessThan(250)
      expect(screen.getByText('250 accounts · 0 selected')).toBeInTheDocument()
    })
  })
})
