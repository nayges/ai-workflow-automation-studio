import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { EmptyState, ErrorBox, Loading, PageHeader, Status } from '../components/ui'
import { when } from '../format'
import { can, useApp, useLoad } from '../state'

export default function Approvals() {
  const { me } = useApp()
  const [tab, setTab] = useState('pending')
  const { data, error, loading, reload } = useLoad(() => api.approvals(tab), [tab])
  const [comments, setComments] = useState<Record<number, string>>({})
  const [err, setErr] = useState('')
  const decide = async (id: number, d: string) => { try { await api.decide(id, d, comments[id] ?? ''); reload() } catch (e) { setErr((e as Error).message) } }
  return (
    <>
      <PageHeader title="Approval queue" subtitle="Human-in-the-loop decisions. Runs pause here and resume on approve or reject."
        actions={<div className="flex gap-1">{['pending', 'approved', 'rejected', 'all'].map((t) => <button key={t} className={t === tab ? 'btn-primary px-3 py-1.5' : 'btn-secondary px-3 py-1.5'} onClick={() => setTab(t)} data-testid={`tab-${t}`}>{t}</button>)}</div>} />
      <ErrorBox message={error || err} />
      {loading && !data ? <Loading /> : !data?.length ? <EmptyState title="Nothing here">No {tab} approvals.</EmptyState> : (
        <div className="grid gap-4 lg:grid-cols-2" data-testid="approval-list">{data.map((a) => (
          <div key={a.id} className="card space-y-2" data-testid={`approval-${a.id}`}>
            <div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold text-slate-900">{a.title}</h2><Status s={a.status} />{a.overdue && <span className="badge bg-rose-100 text-rose-800">SLA breached</span>}</div>
            <div className="text-xs text-slate-500">{a.workflow_name} · <Link className="text-indigo-700" to={`/runs/${a.run_id}`}>run #{a.run_id}</Link> · requested {when(a.created_at)} · due {when(a.due_at)}</div>
            <pre className="max-h-40 overflow-auto rounded bg-slate-50 p-2 text-[11px] text-slate-700">{JSON.stringify(a.payload, null, 2)}</pre>
            {a.status === 'pending' && can(me, 'admin', 'approver') ? <div className="flex flex-wrap gap-2">
              <input className="input flex-1" placeholder="Comment (optional)" value={comments[a.id] ?? ''} onChange={(e) => setComments({ ...comments, [a.id]: e.target.value })} aria-label="Comment" />
              <button className="btn-primary" onClick={() => decide(a.id, 'approved')} data-testid={`approve-${a.id}`}>Approve</button>
              <button className="btn-secondary text-rose-700" onClick={() => decide(a.id, 'rejected')} data-testid={`reject-${a.id}`}>Reject</button></div>
              : a.status !== 'pending' ? <div className="text-xs text-slate-500">Decided by {a.decided_by}{a.comment ? `: “${a.comment}”` : ''}</div> : <div className="text-xs text-slate-500">Only approvers can decide.</div>}
          </div>))}</div>)}
    </>
  )
}
