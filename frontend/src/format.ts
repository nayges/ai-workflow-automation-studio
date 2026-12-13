export const money = (n: number) => n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
export const num = (n: number) => n.toLocaleString('en-US')
export const label = (s: string) => s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
export const when = (s: string | null) => (s ? new Date(s).toLocaleString('en-CA', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
export const STATUS_CLS: Record<string, string> = {
  succeeded: 'bg-emerald-100 text-emerald-800', failed: 'bg-rose-100 text-rose-800', running: 'bg-violet-100 text-violet-800', queued: 'bg-slate-100 text-slate-700',
  waiting_approval: 'bg-amber-100 text-amber-800', waiting: 'bg-amber-100 text-amber-800', skipped: 'bg-slate-100 text-slate-700', handled: 'bg-orange-100 text-orange-800',
  reused: 'bg-indigo-50 text-indigo-700', active: 'bg-emerald-100 text-emerald-800', draft: 'bg-slate-100 text-slate-700', archived: 'bg-slate-200 text-slate-700',
  pending: 'bg-amber-100 text-amber-800', approved: 'bg-emerald-100 text-emerald-800', rejected: 'bg-rose-100 text-rose-800', open: 'bg-rose-100 text-rose-800',
  replayed: 'bg-indigo-50 text-indigo-700', resolved: 'bg-emerald-100 text-emerald-800',
}
export const NODE_META: Record<string, { label: string; color: string; icon: string }> = {
  trigger: { label: 'Trigger', color: '#6366f1', icon: '⚡' }, http: { label: 'HTTP request', color: '#0ea5e9', icon: '🌐' },
  ai: { label: 'AI step', color: '#a855f7', icon: '✨' }, condition: { label: 'Condition', color: '#f59e0b', icon: '◆' },
  transform: { label: 'Transform', color: '#14b8a6', icon: '⇄' }, approval: { label: 'Human approval', color: '#ec4899', icon: '✋' },
  delay: { label: 'Delay', color: '#64748b', icon: '⏱' }, notify: { label: 'Notify', color: '#22c55e', icon: '✉' },
}
export const HANDLES: Record<string, string[]> = {
  trigger: ['out'], http: ['out', 'error'], ai: ['out', 'error'], transform: ['out', 'error'], condition: ['true', 'false', 'error'],
  approval: ['approved', 'rejected'], delay: ['out'], notify: ['out', 'error'],
}
export const DEFAULT_CONFIG: Record<string, Record<string, unknown>> = {
  trigger: { kind: 'manual' }, http: { method: 'POST', url: 'https://api.example/records', retries: 2, backoff_s: 1 },
  ai: { task: 'classify', input: '{{ trigger.text }}', labels: ['billing', 'technical', 'sales'] }, condition: { expression: "steps.ai.label == 'billing'" },
  transform: { mapping: { total: 'trigger.amount * 1.13' } }, approval: { title: 'Please review', sla_hours: 8 },
  delay: { seconds: 2 }, notify: { channel: 'slack', to: '#ops', message: 'Run {{ run.id }} finished' },
}
