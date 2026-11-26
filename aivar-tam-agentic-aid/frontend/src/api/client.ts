import type {
  CreateJobBody,
  HealthResponse,
  Job,
  PortfolioResponse,
} from './types'

let cachedBase: string | null = null

async function apiBase(): Promise<string> {
  if (cachedBase) return cachedBase
  try {
    const res = await fetch('/config.json', { cache: 'no-store' })
    if (res.ok) {
      const cfg = (await res.json()) as { apiBase?: string }
      cachedBase = (cfg.apiBase || '/api').replace(/\/$/, '')
      return cachedBase
    }
  } catch {
    /* fall through */
  }
  cachedBase = '/api'
  return cachedBase
}

async function request<T>(
  path: string,
  init?: RequestInit & { signal?: AbortSignal },
): Promise<T> {
  const base = await apiBase()
  const res = await fetch(`${base}${path}`, {
    ...init,
    headers: {
      'content-type': 'application/json',
      ...(init?.headers || {}),
    },
  })
  const text = await res.text()
  let body: unknown = {}
  try {
    body = text ? JSON.parse(text) : {}
  } catch {
    body = { error: text || res.statusText }
  }
  if (!res.ok) {
    const err = body as { error?: string }
    throw new Error(err.error || `Request failed (${res.status})`)
  }
  return body as T
}

export function getHealth(signal?: AbortSignal) {
  return request<HealthResponse>('/health', { signal })
}

export function getPortfolio(signal?: AbortSignal) {
  return request<PortfolioResponse>('/portfolio', { signal })
}

export function createJob(body: CreateJobBody, signal?: AbortSignal) {
  return request<{ job_id: string }>('/jobs', {
    method: 'POST',
    body: JSON.stringify(body),
    signal,
  })
}

export function getJob(jobId: string, signal?: AbortSignal) {
  return request<Job>(`/jobs/${encodeURIComponent(jobId)}`, { signal })
}

export function getDownloadUrl(jobId: string, signal?: AbortSignal) {
  return request<{ url: string }>(
    `/jobs/${encodeURIComponent(jobId)}/download`,
    { signal },
  )
}
