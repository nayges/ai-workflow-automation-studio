import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { EmptyState, ErrorBox, Loading, PageHeader, Section, Status } from '../components/ui'
import { when } from '../format'
import { can, useApp, useLoad } from '../state'

export default function DeadLetters() {
  const { me } = useApp()
  const nav = useNavigate()
  const [tab, setTab] = useState('open')
  const { data, error, loading, reload } = useLoad(() => api.deadLetters(tab), [tab])
  const [err, setErr] = useState('')
  const builder = can(me, 'admin', 'builder')
  return (
    <>
      <PageHeader title="Dead-letter list" subtitle="Runs that failed after all retries with no error branch. Replay from the failed step or resolve manually."
        actions={<div className="flex gap-1">{['open', 'replayed', 'resolved', 'all'].map((t) => <button key={t} className={t === tab ? 'btn-primary px-3 py-1.5' : 'btn-secondary px-3 py-1.5'} onClick={() => setTab(t)}>{t}</button>)}</div>} />
      <ErrorBox message={error || err} />
      {loading && !data ? <Loading /> : !data?.length ? <EmptyState title="Inbox zero">No {tab} dead letters.</EmptyState> : (
        <Section title={`${data.length} entries`}><div className="overflow-x-auto"><table className="w-full text-sm" data-testid="dlq-table"><thead><tr className="text-left text-slate-500"><th className="py-2">Run</th><th>Workflow</th><th>Step</th><th>Error</th><th>Attempts</th><th>Status</th><th>When</th><th></th></tr></thead>
          <tbody className="divide-y divide-slate-100">{data.map((d) => (
            <tr key={d.id}><td className="py-2"><Link className="text-indigo-700" to={`/runs/${d.run_id}`}>#{d.run_id}</Link></td><td>{d.workflow_name}</td><td>{d.node_id}</td><td className="text-rose-700">{d.error}</td><td>{d.attempts}</td><td><Status s={d.status} /></td><td>{when(d.created_at)}</td>
              <td className="whitespace-nowrap">{builder && d.status === 'open' && <><button className="btn-primary mr-1 px-2 py-1" data-testid={`dl-replay-${d.id}`} onClick={async () => { try { const r = await api.replay(d.run_id); nav(`/runs/${r.run_id}`) } catch (e) { setErr((e as Error).message) } }}>Replay</button>
                <button className="btn-secondary px-2 py-1" data-testid={`dl-resolve-${d.id}`} onClick={async () => { try { await api.resolve(d.id, 'resolved from UI'); reload() } catch (e) { setErr((e as Error).message) } }}>Resolve</button></>}</td></tr>))}</tbody></table></div></Section>)}
    </>
  )
}
