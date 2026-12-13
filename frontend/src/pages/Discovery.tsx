import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section } from '../components/ui'
import { money } from '../format'
import { can, useApp, useLoad } from '../state'

const SAMPLE = 'case_id,activity,timestamp,resource\nA1,Receive order email,2026-11-02T09:00:00,clerk-1\nA1,Enter order in ERP,2026-11-02T09:40:00,clerk-1\nA1,Approve discount,2026-11-02T15:00:00,lead-1\nA1,Send confirmation,2026-11-02T15:10:00,clerk-2\nA2,Receive order email,2026-11-03T10:00:00,clerk-2\nA2,Enter order in ERP,2026-11-03T10:30:00,clerk-2\nA2,Send confirmation,2026-11-03T10:45:00,clerk-2\n'

export default function Discovery() {
  const { me } = useApp()
  const nav = useNavigate()
  const { data: sets, reload } = useLoad(api.datasets)
  const [sel, setSel] = useState<number | null>(null)
  const id = sel ?? sets?.[0]?.id ?? null
  const { data: a, loading, error } = useLoad(() => (id ? api.analysis(id) : Promise.resolve(null)), [id])
  const [name, setName] = useState('Order handling')
  const [csv, setCsv] = useState(SAMPLE)
  const [err, setErr] = useState('')
  useEffect(() => setErr(''), [id])
  const builder = can(me, 'admin', 'builder')
  return (
    <>
      <PageHeader title="Process discovery" subtitle="Mine an event log for variants and bottlenecks, then turn the best candidates into workflows."
        actions={<select className="input w-64" value={id ?? ''} onChange={(e) => setSel(Number(e.target.value))} data-testid="dataset-select" aria-label="Dataset">{sets?.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.cases} cases)</option>)}</select>} />
      <ErrorBox message={error || err} />
      {loading && !a ? <Loading /> : a && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4"><div className="card"><div className="text-xs uppercase text-slate-500">Cases</div><div className="text-2xl font-semibold text-slate-900" data-testid="cases">{a.cases}</div></div>
            <div className="card"><div className="text-xs uppercase text-slate-500">Events</div><div className="text-2xl font-semibold text-slate-900">{a.events}</div></div>
            <div className="card"><div className="text-xs uppercase text-slate-500">Variants</div><div className="text-2xl font-semibold text-slate-900">{a.variant_count}</div></div>
            <div className="card"><div className="text-xs uppercase text-slate-500">Median case time</div><div className="text-2xl font-semibold text-slate-900">{a.median_case_hours} h</div></div></div>
          <div className="grid gap-6 lg:grid-cols-2">
            <Section title="Process variants" subtitle="Most frequent activity sequences">
              <ul className="space-y-3" data-testid="variants">{a.variants.slice(0, 5).map((v) => (
                <li key={v.rank} className="rounded-lg border border-slate-200 p-3"><div className="mb-1 flex items-center justify-between text-xs text-slate-500"><span>#{v.rank} · {v.cases} cases ({Math.round(v.share * 100)}%) · median {v.median_hours} h</span>
                  {builder && <button className="btn-secondary px-2 py-1" data-testid={`draft-${v.rank}`} onClick={async () => { try { const r = await api.draft(id!, v.rank); nav(`/workflows/${r.workflow_id}`) } catch (e) { setErr((e as Error).message) } }}>Generate draft workflow</button>}</div>
                  <div className="flex flex-wrap items-center gap-1 text-xs">{v.path.map((p, i) => <span key={i} className="flex items-center gap-1"><span className="rounded bg-indigo-50 px-1.5 py-0.5 text-indigo-700">{p}</span>{i < v.path.length - 1 && '→'}</span>)}</div>
                  <div className="mt-2 h-1.5 rounded bg-slate-100"><div className="h-1.5 rounded bg-indigo-500" style={{ width: `${v.share * 100}%` }} /></div></li>))}</ul>
            </Section>
            <Section title="Bottlenecks" subtitle="Hand-offs with the longest median wait">
              <div className="h-64" data-testid="bottlenecks"><ResponsiveContainer><BarChart data={a.bottlenecks.map((b) => ({ ...b, edge: `${b.from} → ${b.to}` }))} layout="vertical" margin={{ left: 40 }}><CartesianGrid strokeDasharray="3 3" /><XAxis type="number" fontSize={11} unit=" h" /><YAxis type="category" dataKey="edge" width={190} fontSize={10} /><Tooltip /><Bar dataKey="median_wait_h" name="median wait (h)" fill="#f43f5e" /></BarChart></ResponsiveContainer></div>
            </Section>
          </div>
          <Section title="Automation candidates" subtitle={`Estimated ROI at ${money(a.assumptions.hourly_cost)}/h. ${a.assumptions.note}`}>
            <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="candidates"><thead><tr className="text-left text-slate-500"><th className="py-2">Activity</th><th>Category</th><th>Suggested step</th><th>Score</th><th>Volume/yr</th><th>Hours saved/yr</th><th>Savings/yr</th><th>ROI</th><th>Payback</th></tr></thead>
              <tbody className="divide-y divide-slate-100">{a.candidates.map((c) => <tr key={c.activity}><td className="py-2 font-medium text-slate-900">{c.activity}{c.rework_cases > 0 && <span className="badge ml-1 bg-orange-100 text-orange-800">rework ×{c.rework_cases}</span>}</td><td>{c.category}</td><td>{c.suggested_node}</td><td>{c.automation_score}</td><td>{Math.round(c.occurrences)}</td><td>{c.annual_hours_saved}</td><td>{money(c.annual_savings)}</td><td>{c.roi_pct}%</td><td>{c.payback_months ?? '—'} mo</td></tr>)}</tbody></table></div>
          </Section>
        </>)}
      {builder && <Section title="Upload an event log" subtitle="CSV with case_id, activity, timestamp (ISO-8601) and optional resource. Max 20,000 rows.">
        <div className="space-y-2"><input className="input max-w-sm" value={name} onChange={(e) => setName(e.target.value)} aria-label="Dataset name" data-testid="upload-name" />
          <textarea className="input h-32 font-mono text-xs" value={csv} onChange={(e) => setCsv(e.target.value)} aria-label="CSV" data-testid="upload-csv" />
          <div className="flex gap-2"><input type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setCsv(await f.text()) }} />
            <button className="btn-primary" data-testid="upload" onClick={async () => { try { const d = await api.upload(name, csv); reload(); setSel(d.id) } catch (e) { setErr((e as Error).message) } }}>Analyze log</button></div></div>
      </Section>}
    </>
  )
}
