import type { RegistryResult } from '../lib/registryFetch'
import {
  ApiError,
  type CreateJobBody,
  type HealthResponse,
  type Job,
  type PortfolioResponse,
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
  init?: RequestInit & { signal?: AbortSignal; etag?: string },
): Promise<T & { _etag?: string; _notModified?: boolean }> {
  const base = await apiBase()
  const headers: Record<string, string> = {
    'content-type': 'application/json',
    ...(init?.headers as Record<string, string> | undefined),
  }
  if (init?.etag) headers['If-None-Match'] = init.etag
  const res = await fetch(`${base}${path}`, {
    ...init,
    headers,
  })
  if (res.status === 304) {
    return { _notModified: true } as T & { _notModified: boolean }
  }
  const text = await res.text()
  let body: Record<string, unknown> = {}
  try {
    body = text ? (JSON.parse(text) as Record<string, unknown>) : {}
  } catch {
    body = { error: text || res.statusText }
  }
  if (!res.ok) {
    const offending = body.offending_ids
    throw new ApiError(String(body.error || `Request failed (${res.status})`), {
      status: res.status,
      code: typeof body.code === 'string' ? body.code : undefined,
      offending_ids: Array.isArray(offending)
        ? offending.map(String)
        : [],
    })
  }
  const etag = res.headers.get('ETag') || undefined
  return { ...(body as T), _etag: etag }
}

export function getHealth(signal?: AbortSignal) {
  return request<HealthResponse>('/health', { signal })
}

/** @deprecated Prefer getRegistry. */
export function getPortfolio(signal?: AbortSignal) {
  return request<PortfolioResponse>('/portfolio', { signal })
}

/** Conditional GET: pass the last ETag; a 304 resolves to `{ _notModified: true }`. */
export function getRegistry(
  signal?: AbortSignal,
  etag?: string,
): Promise<RegistryResult> {
  return request<Record<string, unknown>>('/registry', {
    signal,
    etag,
  }) as Promise<RegistryResult>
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
