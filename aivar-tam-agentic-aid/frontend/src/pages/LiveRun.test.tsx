import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SOURCE_ORDER, type Job } from '../api/types'

vi.mock('../api/client', () => ({ getJob: vi.fn() }))

import { getJob } from '../api/client'
import { LiveRunPage } from './LiveRun'

const tile = (label: string) => screen.getByText(label).parentElement!.parentElement!

function renderRun(jobId = 'j1') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/run/${jobId}`]}>
        <Routes>
          <Route path="run/:jobId" element={<LiveRunPage />} />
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
  created_at: '2026-12-01T10:00:00Z',
  account_ids: ['111122223333', '444455556666', '777788889999'],
  accounts_done: 1,
  accounts_total: 3,
  account_status: {
    '111122223333': 'ok',
    '444455556666': 'running',
    '777788889999': 'queued',
  },
  sources: Object.fromEntries(
    SOURCE_ORDER.map((k, i) => [k, { status: i < 2 ? 'ok' : 'insufficient' }]),
  ),
  ...over,
})

beforeEach(() => vi.mocked(getJob).mockResolvedValue(job()))
afterEach(() => vi.clearAllMocks())

describe('Live Run', () => {
  it('shows numeric accounts done over total', async () => {
    renderRun()
    await waitFor(() =>
      expect(within(tile('Accounts done')).getByText('1/3')).toBeInTheDocument(),
    )
  })

  it('lists per-account progress from account_status as labelled chips', async () => {
    renderRun()
    const section = (await screen.findByText('Per-account progress')).closest('section')!
    expect(within(section).getByText('Done')).toBeInTheDocument()
    expect(within(section).getByText('Running')).toBeInTheDocument()
    expect(within(section).getByText('Queued')).toBeInTheDocument()
    expect(within(section).getByText('111122223333')).toBeInTheDocument()
  })

  it('tolerates string numbers', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ accounts_done: '2', accounts_total: '3' }))
    renderRun()
    await waitFor(() =>
      expect(within(tile('Accounts done')).getByText('2/3')).toBeInTheDocument(),
    )
  })

  it('uses eight sources as the denominator', async () => {
    renderRun()
    await waitFor(() =>
      expect(within(tile('Sources ok')).getByText('2/8')).toBeInTheDocument(),
    )
  })
})
