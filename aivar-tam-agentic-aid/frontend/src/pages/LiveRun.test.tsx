import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SOURCE_ORDER, type Job } from '../api/types'

vi.mock('../api/client', () => ({ getJob: vi.fn() }))

import { getJob } from '../api/client'
import { LiveRunPage } from './LiveRun'

function renderRun(jobId = 'j1') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/run/${jobId}`]}>
        <Routes>
          <Route path="run/:jobId" element={<LiveRunPage />} />
          <Route path="results/:jobId" element={<p>results page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const job = (over: Partial<Job> = {}): Job => ({
  job_id: 'j1',
  status: 'running',
  stage: 'collect_cost',
  customer_name: 'Acme',
  report_type: 'qbr',
  source_totals: { cost: 1, inventory: 8 },
  source_progress: { cost: { payer: 'ok' }, inventory: { a: 'ok', b: 'ok', c: 'partial' } },
  ...over,
})

const fill = (key: string) => screen.getByTestId(`bar-${key}`).style.width

beforeEach(() => vi.mocked(getJob).mockResolvedValue(job()))
afterEach(() => {
  vi.clearAllMocks()
  vi.useRealTimers()
})

describe('Run', () => {
  it('shows eight labelled bars in order and no timer, tiles or log', async () => {
    renderRun()
    await screen.findByRole('heading', { name: 'Acme' })
    const bars = screen.getAllByRole('progressbar')
    expect(bars.map((b) => b.getAttribute('aria-label'))).toEqual([
      'Cost',
      'Commitments',
      'Optimization',
      'Trusted Advisor',
      'Support',
      'Inventory',
      'Security',
      'Cross-account references',
    ])
    expect(screen.queryByText(/elapsed/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/activity log/i)).not.toBeInTheDocument()
    expect(screen.queryByText('Live Run')).not.toBeInTheDocument()
  })

  it('fills each bar with its real share and shows a fraction only when total > 1', async () => {
    renderRun()
    await screen.findByRole('heading', { name: 'Acme' })
    expect(fill('cost')).toBe('100%')
    expect(fill('inventory')).toBe('37.5%')
    expect(fill('security')).toBe('0%')
    expect(screen.getByText(/3 of 8/)).toBeInTheDocument()
    expect(screen.queryByText(/1 of 1/)).not.toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Inventory' })).toHaveAttribute(
      'aria-valuenow',
      '38',
    )
  })

  it('marks limited and unavailable sources with a short word', async () => {
    vi.mocked(getJob).mockResolvedValue(
      job({
        source_totals: { inventory: 3, support: 2 },
        source_progress: { inventory: { a: 'ok', b: 'partial' }, support: { a: 'error', b: 'error' } },
      }),
    )
    renderRun()
    expect(await screen.findByText('Limited')).toBeInTheDocument()
    expect(screen.getByText('Unavailable')).toBeInTheDocument()
  })

  it('falls back to the sources map when the job has no unit progress', async () => {
    vi.mocked(getJob).mockResolvedValue(
      job({
        source_totals: undefined,
        source_progress: undefined,
        sources: Object.fromEntries(SOURCE_ORDER.slice(0, 2).map((k) => [k, { status: 'ok' }])),
      }),
    )
    renderRun()
    await screen.findByRole('heading', { name: 'Acme' })
    expect(fill('cost')).toBe('100%')
    expect(fill('commitments')).toBe('100%')
    expect(fill('optimization')).toBe('0%')
  })

  it('shows one friendly status line while collecting', async () => {
    renderRun()
    expect(await screen.findByText('Collecting data')).toBeInTheDocument()
  })

  it('moves to the later stages once every bar is complete', async () => {
    const all = Object.fromEntries(SOURCE_ORDER.map((k) => [k, { status: 'ok' }]))
    const done = { source_totals: undefined, source_progress: undefined, sources: all }
    vi.mocked(getJob).mockResolvedValue(job({ ...done, stage: 'collect_inv_sec' }))
    const first = renderRun()
    expect(await screen.findByText('Preparing your data')).toBeInTheDocument()
    first.unmount()
    vi.mocked(getJob).mockResolvedValue(job({ ...done, stage: 'build' }))
    renderRun()
    expect(await screen.findByText('Writing the deck')).toBeInTheDocument()
  })

  it('falls back to the review type when there is no customer name', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ customer_name: undefined }))
    renderRun()
    expect(await screen.findByRole('heading', { name: 'QBR review' })).toBeInTheDocument()
  })

  it('offers Retry and Back when stalled', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ status: 'stalled' }))
    renderRun()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/stopped reporting progress/i)
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back' })).toHaveAttribute('href', '/')
  })

  it('shows a short failure and a way back when failed', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ status: 'failed', error: 'Role not assumable' }))
    renderRun()
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Role not assumable')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Try again' })).toHaveAttribute('href', '/')
  })

  it('opens the results after success', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ status: 'succeeded' }))
    renderRun()
    expect(await screen.findByText('Opening your deck…')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('results page')).toBeInTheDocument(), {
      timeout: 3000,
    })
  })
})
