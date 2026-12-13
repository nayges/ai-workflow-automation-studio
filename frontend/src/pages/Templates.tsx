import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader } from '../components/ui'
import { NODE_META } from '../format'
import { can, useApp, useLoad } from '../state'

export default function Templates() {
  const { me } = useApp()
  const nav = useNavigate()
  const { data, loading } = useLoad(api.templates)
  const [err, setErr] = useState('')
  if (loading && !data) return <Loading />
  return (
    <>
      <PageHeader title="Template gallery" subtitle="Production-style starting points. Each one is a valid DAG you can run immediately." />
      <ErrorBox message={err} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" data-testid="template-grid">
        {data?.map((t) => (
          <div key={t.key} className="card flex flex-col gap-3" data-testid={`template-${t.key}`}>
            <div><div className="text-xs font-medium uppercase text-indigo-600">{t.category}</div><h2 className="text-lg font-semibold text-slate-900">{t.name}</h2></div>
            <p className="flex-1 text-sm text-slate-600">{t.description}</p>
            <div className="flex flex-wrap gap-1">{t.node_types.map((n) => <span key={n} className="badge text-white" style={{ background: NODE_META[n]?.color }}>{NODE_META[n]?.icon} {NODE_META[n]?.label}</span>)}</div>
            <div className="flex items-center justify-between text-xs text-slate-500"><span>{t.node_count} steps · replaces ~{t.manual_minutes_per_run} min of manual work</span>
              {can(me, 'admin', 'builder') && <button className="btn-primary px-3 py-1.5" data-testid={`use-${t.key}`} onClick={async () => { try { const w = await api.useTemplate(t.key); nav(`/workflows/${w.id}`) } catch (e) { setErr((e as Error).message) } }}>Use template</button>}</div>
          </div>))}
      </div>
    </>
  )
}
