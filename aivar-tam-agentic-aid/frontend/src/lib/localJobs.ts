const KEY = 'aivar-tam-aid-past-jobs'

export interface PastJobMeta {
  job_id: string
  customer_name: string
  created_at: string
  status?: string
}

export function loadPastJobs(): PastJobMeta[] {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as PastJobMeta[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function rememberJob(meta: PastJobMeta): void {
  const list = loadPastJobs().filter((j) => j.job_id !== meta.job_id)
  list.unshift(meta)
  localStorage.setItem(KEY, JSON.stringify(list.slice(0, 20)))
}

export function updatePastJobStatus(jobId: string, status: string): void {
  const list = loadPastJobs().map((j) =>
    j.job_id === jobId ? { ...j, status } : j,
  )
  localStorage.setItem(KEY, JSON.stringify(list))
}
