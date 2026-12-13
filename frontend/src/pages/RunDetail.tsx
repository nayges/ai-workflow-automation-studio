import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section, Status } from '../components/ui'
import { NODE_META, when } from '../format'
import { can, useApp } from '../state'
import type { RunDetail as RD } from '../types'

const Json = ({ v }: { v: unknown }) => <pre className="max-h-48 overflow-auto rounded bg-slate-50 p-2 text-[11px] text-slate-700">{JSON.stringify(v, null, 2)}</pre>

export default function RunDetail() {
  const { id } = useParams()
  const { me } = useApp()
  const nav = useNavigate()
  const [r, setR] = useState<RD | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    let alive = true
    let t: number | undefined
    const load = () => api.runDetail(Number(id)).then((d) => { if (!alive) return; setR(d); if (['queued', 'running'].includes(d.status)) t = window.setTimeout(load, 700) }).catch((e) => setErr(e.message))
    load()
    return () => { alive = false; clearTimeout(t) }
  }, [id])
  if (err) return <ErrorBox message={err} />
  if (!r) return <Loading />
  return (
    <>
      <PageHeader title={`Run #${r.id}`} subtitle={<span className="flex flex-wrap items-center gap-2"><Status s={r.status} testId="run-status" /><Link className="text-indigo-700" to={`/workflows/${r.workflow_id}`}>{r.workflow_name}</Link> · {r.trigger} · {when(r.created_at)} · est. ${r.cost_usd.toFixed(4)}{r.replay_of && <> · replay of <Link className="text-indigo-700" to={`/runs/${r.replay_of}`}>#{r.replay_of}</Link></>}</span>}
        actions={r.can_replay && can(me, 'admin', 'builder') && <button className="btn-primary" data-testid="replay" onClick={async () => { try { const x = await api.replay(r.id); nav(`/runs/${x.run_id}`) } catch (e) { setErr((e as Error).message) } }}>Replay from failed step</button>} />
      {r.error && <ErrorBox message={`Failed at ${r.failed_node}: ${r.error}`} />}
      <p className="text-xs text-slate-500">Personal data (emails, phone numbers, card and ID numbers) is masked in this view.</p>
      {!r.steps_retained ? <Section title="Archived run"><p className="text-sm text-slate-500">Step logs are retained for 14 days; this run keeps its summary only.</p></Section> : (
        <ol className="relative space-y-4 border-l-2 border-slate-200 pl-6" data-testid="timeline">
          {r.steps.map((s) => (
            <li key={s.node_id} className="card relative p-4" data-testid={`step-${s.node_id}`}>
              <span className="absolute -left-[33px] top-5 flex h-5 w-5 items-center justify-center rounded-full text-[10px] text-white" style={{ background: NODE_META[s.node_type]?.color }}>{NODE_META[s.node_type]?.icon}</span>
              <div className="flex flex-wrap items-center gap-2"><span className="font-semibold text-slate-900">{s.label}</span><span className="text-xs text-slate-500">{NODE_META[s.node_type]?.label}</span><Status s={s.status} />
                {s.attempts > 1 && <span className="badge bg-orange-100 text-orange-800">{s.attempts} attempts</span>}<span className="ml-auto text-xs text-slate-500">{s.duration_ms} ms</span></div>
              {s.error && <div className="mt-1 text-sm text-rose-700">{s.error}</div>}
              <ul className="mt-2 space-y-0.5 text-xs text-slate-600">{s.logs.map((l, i) => <li key={i}><span className={l.level === 'error' ? 'text-rose-700' : l.level === 'warn' ? 'text-amber-800' : ''}>[{l.level}]</span> {l.msg}</li>)}</ul>
              {s.status !== 'skipped' && <details className="mt-2"><summary className="cursor-pointer text-xs text-indigo-700">Input / output</summary><div className="mt-2 grid gap-2 md:grid-cols-2"><Json v={s.input} /><Json v={s.output} /></div></details>}
            </li>))}
        </ol>)}
    </>
  )
}
