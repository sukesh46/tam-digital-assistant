import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SOURCE_ORDER, type Job } from '../api/types'

vi.mock('../api/client', () => ({ getJob: vi.fn(), getDownloadUrl: vi.fn() }))

import { getDownloadUrl, getJob } from '../api/client'
import { ResultsPage } from './Results'

afterEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

const job = (over: Partial<Job> = {}): Job => ({
  job_id: 'j1',
  status: 'succeeded',
  customer_name: 'Acme',
  report_type: 'qbr',
  result: { s3_key: 'jobs/j1/QBR.pptx', slide_count: 12 },
  sources: Object.fromEntries(SOURCE_ORDER.map((k) => [k, { status: 'ok' }])),
  ...over,
})

function renderResults(path = '/results/j1') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="results" element={<ResultsPage />} />
          <Route path="results/:jobId" element={<ResultsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Results', () => {
  it('states what was generated with one download action and a link onward', async () => {
    vi.mocked(getJob).mockResolvedValue(job())
    renderResults()
    expect(await screen.findByRole('heading', { name: 'QBR review for Acme' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Download deck' })).toBeEnabled()
    expect(screen.getByRole('link', { name: 'Start another review' })).toHaveAttribute('href', '/')
    expect(screen.queryByText(/presigned/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/limited data/i)).not.toBeInTheDocument()
  })

  it('hides the source table behind Details', async () => {
    vi.mocked(getJob).mockResolvedValue(job())
    const { container } = renderResults()
    await screen.findByText('Details')
    const details = container.querySelector('details')!
    expect(details).not.toHaveAttribute('open')
    expect(details).toHaveTextContent('Cross-account references')
    expect(details).toHaveTextContent('12 slides')
  })

  it('adds one short line when the deck used limited data', async () => {
    vi.mocked(getJob).mockResolvedValue(
      job({ sources: { cost: { status: 'ok' }, support: { status: 'insufficient' } } }),
    )
    renderResults()
    expect(await screen.findByRole('status')).toHaveTextContent(/data was limited/i)
  })

  it('downloads through the presigned URL', async () => {
    vi.mocked(getJob).mockResolvedValue(job())
    vi.mocked(getDownloadUrl).mockResolvedValue({ url: 'https://example.test/x.pptx' } as never)
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    renderResults()
    await userEvent.click(await screen.findByRole('button', { name: 'Download deck' }))
    await waitFor(() => expect(getDownloadUrl).toHaveBeenCalledWith('j1'))
    await waitFor(() => expect(click).toHaveBeenCalled())
  })

  it('shows an unfinished review as such, without a download', async () => {
    vi.mocked(getJob).mockResolvedValue(job({ status: 'running' }))
    renderResults()
    expect(await screen.findByText(/not finished/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Download deck' })).not.toBeInTheDocument()
  })

  it('lists past reviews without a job id', async () => {
    localStorage.setItem(
      'aivar-tam-aid-past-jobs',
      JSON.stringify([{ job_id: 'a', customer_name: 'Beta', created_at: '', status: 'succeeded' }]),
    )
    vi.mocked(getJob).mockResolvedValue(job({ job_id: 'a', status: 'succeeded' }))
    renderResults('/results')
    expect(await screen.findByRole('link', { name: /Beta/ })).toHaveAttribute('href', '/results/a')
  })
})
