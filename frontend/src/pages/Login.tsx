import { useState } from 'react'
import { api } from '../api'
import { ThemeToggle } from '../components/Layout'
import { ErrorBox } from '../components/ui'
import { useApp } from '../state'

export default function Login() {
  const { meta, metaError, signIn } = useApp()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const run = async (p: Promise<{ access_token: string; user: Parameters<typeof signIn>[1] }>) => {
    setBusy(true); setError('')
    try { const r = await p; signIn(r.access_token, r.user) } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="min-h-screen px-4 py-10">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3"><img src="/favicon.svg" alt="" className="h-9 w-9" />
            <div><h1 className="text-2xl font-bold text-slate-900">AI Workflow Automation Studio</h1>
              <p className="text-sm text-slate-500">Build, run and measure AI-powered business workflows with humans in the loop.</p></div></div>
          <ThemeToggle />
        </div>
        <ErrorBox message={error || (metaError && `API unavailable: ${metaError}`)} />
        {meta?.mode === 'demo' && (
          <section className="card" data-testid="demo-login">
            <h2 className="text-base font-semibold text-slate-900">Demo sign-in</h2>
            <p className="mb-4 text-sm text-slate-500">Three <strong>fictional</strong> companies. Pick a persona to see role-based access (admin, builder, approver, viewer).</p>
            <div className="grid gap-4 md:grid-cols-3">
              {meta.organizations.map((o) => (
                <div key={o.id} className="rounded-lg border border-slate-200 p-4">
                  <div className="font-semibold text-slate-900">{o.name}</div>
                  <div className="mb-3 text-xs text-slate-500">{o.industry}</div>
                  <div className="space-y-2">
                    {o.personas.map((p) => (
                      <button key={p.id} disabled={busy} data-testid={`persona-${p.id}`} onClick={() => run(api.demoLogin(p.id))}
                        className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-left text-sm hover:bg-slate-50">
                        <span><span className="font-medium text-slate-900">{p.name}</span><br /><span className="text-xs text-slate-500">{p.title}</span></span>
                        <span className="badge bg-indigo-50 text-indigo-700">{p.role}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
        <section className="card max-w-md">
          <h2 className="mb-3 text-base font-semibold text-slate-900">Sign in with email</h2>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(api.login(email, password)) }}>
            <div><label className="label" htmlFor="email">Email</label><input id="email" className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
            <div><label className="label" htmlFor="password">Password</label><input id="password" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
            <button className="btn-primary" disabled={busy} type="submit">Sign in</button>
          </form>
        </section>
      </div>
    </div>
  )
}
