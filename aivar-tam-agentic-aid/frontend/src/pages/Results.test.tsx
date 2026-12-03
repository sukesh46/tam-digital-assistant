import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SOURCE_ORDER, type Job } from '../api/types'

vi.mock('../api/client', () => ({ getJob: vi.fn(), getDownloadUrl: vi.fn() }))

import { getJob } from '../api/client'
import { ResultsPage } from './Results'

afterEach(() => vi.clearAllMocks())

describe('Results', () => {
  it('has no preview placeholder and reports eight sources', async () => {
    const job: Job = {
      job_id: 'j1',
      status: 'succeeded',
      customer_name: 'Acme',
      account_ids: ['111122223333'],
      result: { s3_key: 'jobs/j1/QBR.pptx', slide_count: 12 },
      sources: Object.fromEntries(SOURCE_ORDER.map((k) => [k, { status: 'ok' }])),
    }
    vi.mocked(getJob).mockResolvedValue(job)
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false, gcTime: Infinity } },
    })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/results/j1']}>
          <Routes>
            <Route path="results/:jobId" element={<ResultsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('8/8')).toBeInTheDocument()
    expect(screen.queryByText(/preview coming later/i)).not.toBeInTheDocument()
    // Listed in both the Sections list and the coverage heatmap.
    expect(screen.getAllByText('Cross-account refs').length).toBeGreaterThanOrEqual(2)
  })
})
