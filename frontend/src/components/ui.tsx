import type { ReactNode } from 'react'
import { STATUS_CLS } from '../format'

export function Kpi({ label, value, hint, testId }: { label: string; value: ReactNode; hint?: string; testId?: string }) {
  return (
    <div className="card min-w-0 p-4 sm:p-5" data-testid={testId}>
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 truncate text-xl font-semibold text-slate-900 sm:text-2xl">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  )
}

export function Section({ title, subtitle, children, actions }: { title: string; subtitle?: string; children: ReactNode; actions?: ReactNode }) {
  return (
    <section className="card">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

export function ErrorBox({ message }: { message: string }) {
  if (!message) return null
  return <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">{message}</div>
}

export function Loading({ text = 'Loading…' }: { text?: string }) {
  return <div role="status" data-testid="loading" className="flex items-center justify-center gap-2 py-16 text-slate-500"><Spinner />{text}</div>
}

export function EmptyState({ title, children, action, testId = 'empty-state' }: { title: string; children?: ReactNode; action?: ReactNode; testId?: string }) {
  return (
    <div data-testid={testId} className="card flex flex-col items-center gap-3 py-12 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-full bg-indigo-50 text-2xl text-indigo-600" aria-hidden>∅</div>
      <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
      {children && <div className="max-w-xl text-sm text-slate-500">{children}</div>}
      {action}
    </div>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">{title}</h1>
        {subtitle && <div className="mt-1 text-sm text-slate-500">{subtitle}</div>}
      </div>
      {actions}
    </div>
  )
}

export function Spinner() {
  return <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent align-[-2px]" aria-hidden />
}

export function Status({ s, testId }: { s: string; testId?: string }) {
  return <span data-testid={testId} className={`badge ${STATUS_CLS[s] ?? 'bg-slate-100 text-slate-700'}`}>{s.replace(/_/g, ' ')}</span>
}

export function Badge({ text, cls, testId }: { text: string; cls?: string; testId?: string }) {
  return <span data-testid={testId} className={`badge ${cls ?? 'bg-slate-100 text-slate-700'}`}>{text.replace(/_/g, ' ')}</span>
}
