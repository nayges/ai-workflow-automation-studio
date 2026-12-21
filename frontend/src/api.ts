import type { Analysis, Approval, AuditEvent, Dashboard, Dataset, DeadLetter, Definition, Json, Me, Meta, Run, RunDetail, Template, Workflow } from './types'

export class ApiError extends Error {
  status: number
  issues: { detail: string }[]
  constructor(status: number, message: string, issues: ApiError['issues'] = []) { super(message); this.status = status; this.issues = issues }
}

export const TOKEN_KEY = 'wfstudio_token'
export const token = () => sessionStorage.getItem(TOKEN_KEY)

async function request<T>(path: string, init: RequestInit = {}, extra: Record<string, string> = {}): Promise<T> {
  const headers: Record<string, string> = { ...extra }
  if (init.body) headers['Content-Type'] = 'application/json'
  const t = token()
  if (t) headers.Authorization = `Bearer ${t}`
  let res: Response
  try { res = await fetch(path, { ...init, headers }) } catch { throw new ApiError(0, 'Cannot reach the API server. Is the backend running?') }
  if (!res.ok) {
    let body: { detail?: string; issues?: ApiError['issues']; errors?: { loc: string[]; msg: string }[] } = {}
    try { body = await res.json() } catch { /* non-JSON */ }
    if (res.status === 401 && t) { sessionStorage.removeItem(TOKEN_KEY); window.dispatchEvent(new Event('auth-expired')) }
    const detail = body.errors?.length ? `${body.detail}: ${body.errors.map((e) => `${e.loc.slice(1).join('.')} ${e.msg}`).join('; ')}` : body.detail
    const issues = body.issues ?? []
    throw new ApiError(res.status, (detail ?? `Request failed (${res.status})`) + (issues.length ? ': ' + issues.map((i) => i.detail).join('; ') : ''), issues)
  }
  return res.json() as Promise<T>
}
const send = <T>(method: string, path: string, body: unknown = {}, extra: Record<string, string> = {}) => request<T>(path, { method, body: JSON.stringify(body) }, extra)

interface TokenOut { access_token: string; user: Me }
export const api = {
  meta: () => request<Meta>('/api/meta'),
  demoLogin: (user_id: string) => send<TokenOut>('POST', '/api/auth/demo-login', { user_id }),
  login: (email: string, password: string) => send<TokenOut>('POST', '/api/auth/login', { email, password }),
  me: () => request<Me>('/api/auth/me'),
  dashboard: () => request<Dashboard>('/api/dashboard'),
  workflows: () => request<Workflow[]>('/api/workflows'),
  workflow: (id: number) => request<Workflow>(`/api/workflows/${id}`),
  createWorkflow: (name: string, definition?: Definition) => send<Workflow>('POST', '/api/workflows', { name, definition }),
  updateWorkflow: (id: number, body: Partial<{ name: string; definition: Definition; status: string; manual_minutes_per_run: number }>) => send<Workflow>('PATCH', `/api/workflows/${id}`, body),
  validate: (definition: Definition) => send<{ valid: boolean; issues: string[] }>('POST', '/api/workflows/validate', { definition }),
  templates: () => request<Template[]>('/api/templates'),
  useTemplate: (key: string) => send<Workflow>('POST', `/api/templates/${key}/use`),
  exportJson: (id: number) => request<Record<string, Json>>(`/api/workflows/${id}/export`),
  exportN8n: (id: number) => request<Record<string, Json>>(`/api/workflows/${id}/export/n8n`),
  importJson: (document: unknown) => send<Workflow>('POST', '/api/workflows/import', { document }),
  run: (id: number, input: unknown, key?: string) => send<{ run_id: number; deduplicated: boolean }>('POST', `/api/workflows/${id}/run`, { input }, key ? { 'Idempotency-Key': key } : {}),
  webhook: (id: number) => request<{ url: string; secret: string; scheme: string }>(`/api/workflows/${id}/webhook`),
  runs: (q = '') => request<Run[]>(`/api/runs${q}`),
  runDetail: (id: number) => request<RunDetail>(`/api/runs/${id}`),
  /** Download agent execution traces (all runs matching the filters, or one run) as JSON or CSV. */
  downloadTraces: async (format: 'json' | 'csv', filters: { status?: string | null; runId?: number } = {}) => {
    const qs = new URLSearchParams({ format })
    if (filters.status) qs.set('status', filters.status)
    const path = filters.runId ? `/api/runs/${filters.runId}/trace?${qs}` : `/api/runs/export?${qs}`
    const t = token()
    const res = await fetch(path, { headers: t ? { Authorization: `Bearer ${t}` } : {} })
    if (!res.ok) throw new ApiError(res.status, 'Could not export the execution traces')
    const blob = await res.blob()
    const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? `agent-execution-traces.${format}`
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    return name
  },
  replay: (id: number) => send<{ run_id: number }>('POST', `/api/runs/${id}/replay`),
  approvals: (status = 'pending') => request<Approval[]>(`/api/approvals?status=${status}`),
  decide: (id: number, decision: string, comment: string) => send<Approval>('POST', `/api/approvals/${id}/decide`, { decision, comment: comment || null }),
  deadLetters: (status = 'open') => request<DeadLetter[]>(`/api/dead-letters?status=${status}`),
  resolve: (id: number, note: string) => send<unknown>('POST', `/api/dead-letters/${id}/resolve`, { note }),
  datasets: () => request<Dataset[]>('/api/discovery/datasets'),
  analysis: (id: number) => request<Analysis>(`/api/discovery/datasets/${id}/analysis`),
  upload: (name: string, csv: string) => send<Dataset>('POST', '/api/discovery/datasets', { name, csv }),
  draft: (id: number, variant_rank: number) => send<{ workflow_id: number; name: string }>('POST', `/api/discovery/datasets/${id}/draft-workflow`, { variant_rank }),
  audit: () => request<AuditEvent[]>('/api/audit'),
}
