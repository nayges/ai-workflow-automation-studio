import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useApp } from '../state'

const NAV = [
  { to: '/', label: 'ROI dashboard', id: 'dashboard', end: true, icon: 'M3 20h18v2H3v-2zm2-8h3v6H5v-6zm5-5h3v11h-3V7zm5 3h3v8h-3v-8z' },
  { to: '/workflows', label: 'Workflows', id: 'workflows', icon: 'M4 4h6v6H4V4zm10 10h6v6h-6v-6zM7 10v4h7v2H5v-6h2zm10-6h-3v2h3v4h2V4h-2z' },
  { to: '/templates', label: 'Template gallery', id: 'templates', icon: 'M4 4h7v7H4V4zm9 0h7v7h-7V4zM4 13h7v7H4v-7zm9 0h7v7h-7v-7z' },
  { to: '/runs', label: 'Run history', id: 'runs', icon: 'M13 3a9 9 0 1 0 9 9h-2a7 7 0 1 1-7-7V3zm-1 5v5l4 2 .8-1.6-2.8-1.4V8h-2z' },
  { to: '/approvals', label: 'Approvals', id: 'approvals', icon: 'M9 16.2l-3.5-3.5L4 14.2l5 5 11-11-1.5-1.5L9 16.2z' },
  { to: '/dead-letters', label: 'Dead letters', id: 'dead-letters', icon: 'M12 2L1 21h22L12 2zm1 15h-2v-2h2v2zm0-4h-2V9h2v4z' },
  { to: '/discovery', label: 'Process discovery', id: 'discovery', icon: 'M10 2a8 8 0 0 1 6.3 12.9l5.4 5.4-1.4 1.4-5.4-5.4A8 8 0 1 1 10 2zm0 2a6 6 0 1 0 0 12 6 6 0 0 0 0-12z' },
  { to: '/audit', label: 'Audit log', id: 'audit', icon: 'M6 2h9l5 5v15H6V2zm8 1.5V8h4.5L14 3.5zM8 12h8v2H8v-2zm0 4h8v2H8v-2z' },
]

export function ThemeToggle() {
  const { theme, setTheme } = useApp()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" data-testid="theme-toggle" aria-label={`Switch to ${next} mode`} aria-pressed={theme === 'dark'}
      onClick={() => setTheme(next)} className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
      {theme === 'dark' ? 'Light' : 'Dark'}
    </button>
  )
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { meta, me } = useApp()
  return (
    <div className="flex h-full flex-col gap-5 bg-slate-900 py-5 text-slate-200">
      <div className="flex items-center gap-2 px-5 font-semibold text-white">
        <img src="/favicon.svg" alt="" className="h-7 w-7" />
        <span className="leading-tight">AI Workflow<br />Automation Studio</span>
      </div>
      <nav aria-label="Main" className="flex flex-1 flex-col gap-0.5 px-2">
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.end} onClick={onNavigate} data-testid={`nav-${n.id}`}
            className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-indigo-600 font-medium text-white' : 'text-slate-300 hover:bg-slate-800 hover:text-white'}`}>
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="currentColor" aria-hidden><path d={n.icon} /></svg>{n.label}
          </NavLink>
        ))}
      </nav>
      <div className="space-y-1 px-5 text-xs text-slate-400">
        <div>Org: <span data-testid="org-name" className="font-medium text-slate-200">{me?.org_name ?? '—'}</span></div>
        <div>Signed in: <span data-testid="whoami" className="font-medium text-slate-200">{me ? `${me.name} (${me.role})` : '—'}</span></div>
        <div>AI provider: {meta?.ai_provider ?? '…'}</div>
      </div>
    </div>
  )
}

export function Layout({ children }: { children: ReactNode }) {
  const { meta, metaError, signOut } = useApp()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => setOpen(false), [loc.pathname])
  return (
    <div className="flex min-h-screen text-slate-800">
      <aside className="hidden w-60 shrink-0 bg-slate-900 lg:block"><div className="sticky top-0 h-screen overflow-y-auto"><Sidebar /></div></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button className="absolute inset-0 bg-slate-900/60" aria-label="Close menu" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85%] shadow-xl"><Sidebar onNavigate={() => setOpen(false)} /></div>
        </div>
      )}
      <div className="min-w-0 flex-1 overflow-x-clip">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-2.5 backdrop-blur sm:px-6">
          <button className="rounded-lg p-2 text-slate-700 hover:bg-slate-100 lg:hidden" aria-label="Open menu" data-testid="menu-button" onClick={() => setOpen(true)}>
            <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor" aria-hidden><path d="M3 6h18v2H3V6zm0 5h18v2H3v-2zm0 5h18v2H3v-2z" /></svg>
          </button>
          <span className="truncate font-semibold text-slate-900 lg:hidden">Automation Studio</span>
          <div className="ml-auto flex items-center gap-2">
            {meta && <span className={`badge hidden sm:inline-block ${meta.mode === 'demo' ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'}`}>{meta.mode === 'demo' ? 'Demo mode' : 'Production'}</span>}
            <ThemeToggle />
            <button className="btn-secondary px-3 py-1.5" data-testid="sign-out" onClick={signOut}>Sign out</button>
          </div>
        </header>
        {meta?.mode === 'demo' && (
          <div data-testid="demo-banner" className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs text-amber-900 sm:text-sm">
            <strong>Demo mode</strong> — every organization, person and number is <strong>synthetic</strong>. AI steps use a deterministic mock provider, HTTP steps hit a built-in simulator, and notifications are logged, never sent.
          </div>
        )}
        {metaError && <div role="alert" className="bg-rose-50 px-4 py-2 text-center text-sm text-rose-800">API unavailable: {metaError}</div>}
        <main className="mx-auto max-w-7xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">{children}</main>
        <footer className="border-t border-slate-200 px-4 py-6 text-center text-xs text-slate-500">{meta?.disclaimer}</footer>
      </div>
    </div>
  )
}
