import type {
  ChatMessage,
  ChatSession,
  DocumentRecord,
  ExtractionRules,
  FTEDatapoint,
  HealthStatus,
  SustainabilityTarget,
  UploadResponse,
} from './types'

/** Relative base: Vite proxies /api to the backend in dev, same-origin in prod. */
const BASE = '/api'

class ApiError extends Error {
  // Declared explicitly rather than as a constructor parameter property:
  // tsconfig enables `erasableSyntaxOnly`, which disallows that shorthand.
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...init,
  })

  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`
    try {
      const payload = await response.json()
      if (payload?.detail) {
        detail = typeof payload.detail === 'string' ? payload.detail : JSON.stringify(payload.detail)
      }
    } catch {
    }
    throw new ApiError(detail, response.status)
  }

  if (response.status === 204) { 
    return undefined as T 
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<HealthStatus>('/health'),

  documents: () => request<DocumentRecord[]>('/documents'),

  uploadDocument: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<UploadResponse>('/documents', { method: 'POST', body: form })
  },

  fte: (params?: { company?: string; fiscal_year?: number; document_id?: string }) =>
    request<FTEDatapoint[]>(`/extractions/fte${qs(params)}`),

  sustainability: (params?: {
    company?: string
    fiscal_year?: number
    document_id?: string
    category?: string
  }) => request<SustainabilityTarget[]>(`/extractions/sustainability${qs(params)}`),

  extractionRules: () => request<ExtractionRules>('/extractions/rules'),

  sessions: () => request<ChatSession[]>('/chat/sessions'),

  createSession: () => request<ChatSession>('/chat/sessions', { method: 'POST', body: '{}' }),

  messages: (sessionId: string) =>
    request<ChatMessage[]>(`/chat/sessions/${sessionId}/messages`),
}

function qs(params?: Record<string, string | number | undefined>): string {
  if (!params) return ''
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const encoded = search.toString()
  return encoded ? `?${encoded}` : ''
}

export { ApiError }