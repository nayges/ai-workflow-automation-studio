import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section, Status } from '../components/ui'
import { when } from '../format'
import { useLoad } from '../state'

export default function Runs() {
  const [sp, setSp] = useSearchParams()
  const q = sp.toString()
  const { data, error, loading } = useLoad(() => api.runs(`?limit=100${q ? '&' + q : ''}`), [q])
  return (
    <>
      <PageHeader title="Run history" subtitle="Every execution with its trigger, outcome, duration and estimated cost. Runs older than 14 days keep a summary only."
        actions={<select className="input w-48" value={sp.get('status') ?? ''} onChange={(e) => { const n = new URLSearchParams(sp); if (e.target.value) n.set('status', e.target.value); else n.delete('status'); setSp(n) }} data-testid="status-filter" aria-label="Filter by status">
          <option value="">All statuses</option>{['succeeded', 'failed', 'waiting_approval', 'running', 'queued'].map((s) => <option key={s} value={s}>{s}</option>)}</select>} />
      <ErrorBox message={error} />
      {loading && !data ? <Loading /> : (
        <Section title={`${data?.length ?? 0} runs`}>
          <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="runs-table"><thead><tr className="text-left text-slate-500"><th className="py-2">Run</th><th>Workflow</th><th>Status</th><th>Trigger</th><th>Started</th><th>Duration</th><th>Cost</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{data?.map((r) => (
              <tr key={r.id}><td className="py-2"><Link to={`/runs/${r.id}`} className="font-medium text-indigo-700" data-testid={`run-${r.id}`}>#{r.id}</Link>{r.replay_of && <span className="ml-1 text-xs text-slate-500">replay of #{r.replay_of}</span>}</td>
                <td>{r.workflow_name}</td><td><Status s={r.status} /></td><td>{r.trigger}</td><td>{when(r.created_at)}</td><td>{r.duration_ms == null ? '—' : r.duration_ms > 60000 ? `${(r.duration_ms / 3600000).toFixed(1)} h` : `${(r.duration_ms / 1000).toFixed(1)} s`}</td><td>${r.cost_usd.toFixed(4)}</td></tr>))}</tbody></table></div>
        </Section>)}
    </>
  )
}
