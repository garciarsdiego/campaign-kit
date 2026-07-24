// Real API client — talks to the FastAPI backend at /api/* (proxied to
// localhost:8000 in dev by vite.config.ts; same-origin in production).
import {
  ApiError,
  type Api,
  type AuditEntry,
  type ExportResponse,
  type GenerateRequest,
  type GenerateResponse,
  type HowItWorks,
  type ProgressResponse,
  type QualityProfilesResponse,
  type ReviewRequest,
  type ReviewResponse,
  type Run,
  type RunListItem,
  type AssetType,
  type UploadOnePagerResponse,
} from './types'

async function parseBody(res: Response): Promise<unknown> {
  const text = await res.text()
  if (!text) return undefined
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

function friendlyMessage(status: number, payload: unknown): string {
  if (payload && typeof payload === 'object') {
    const obj = payload as Record<string, unknown>
    if (typeof obj.message === 'string') return obj.message
    if (typeof obj.detail === 'string') return obj.detail
    if (typeof obj.error === 'string') return obj.error
  }
  if (typeof payload === 'string' && payload.trim()) return payload
  return `Request failed (${status}).`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers:
      init?.body && !(init.body instanceof FormData)
        ? { 'Content-Type': 'application/json', ...init.headers }
        : init?.headers,
  })
  const payload = await parseBody(res)
  if (!res.ok) {
    throw new ApiError(friendlyMessage(res.status, payload), res.status, payload)
  }
  return payload as T
}

export const client: Api = {
  health: () => request('/health'),

  listRuns: () => request<RunListItem[]>('/runs'),

  getRun: (runId) => request<Run>(`/runs/${encodeURIComponent(runId)}`),

  generate: (req: GenerateRequest) =>
    request<GenerateResponse>('/generate', { method: 'POST', body: JSON.stringify(req) }),

  getProgress: (runId) =>
    request<ProgressResponse>(`/generate/${encodeURIComponent(runId)}/progress`),

  submitReview: (runId, req: ReviewRequest) =>
    request<ReviewResponse>(`/runs/${encodeURIComponent(runId)}/review`, {
      method: 'POST',
      body: JSON.stringify(req),
    }),

  approveAsset: async (runId, assetType: AssetType) => {
    await request(`/runs/${encodeURIComponent(runId)}/assets/${assetType}/approve`, {
      method: 'POST',
    })
    // The approve endpoint's own response shape is not load-bearing here —
    // refetch so the UI always renders the server's canonical run state.
    return client.getRun(runId)
  },

  exportRun: (runId) =>
    request<ExportResponse>(`/runs/${encodeURIComponent(runId)}/export`, { method: 'POST' }),

  getAudit: (runId) => request<AuditEntry[]>(`/runs/${encodeURIComponent(runId)}/audit`),

  getHowItWorks: () => request<HowItWorks>('/meta/how-it-works'),

  getQualityProfiles: () => request<QualityProfilesResponse>('/meta/quality-profiles'),

  uploadOnePager: async (file, opts) => {
    const form = new FormData()
    form.append('file', file)
    const query = opts.live ? '?live=true' : ''
    return request<UploadOnePagerResponse>(`/upload-onepager${query}`, {
      method: 'POST',
      body: form,
    })
  },
}
