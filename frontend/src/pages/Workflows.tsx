import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section, Status } from '../components/ui'
import { can, useApp, useLoad } from '../state'

export default function Workflows() {
  const { me } = useApp()
  const nav = useNavigate()
  const { data, error, loading } = useLoad(api.workflows)
  const [name, setName] = useState('')
  const [err, setErr] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const builder = can(me, 'admin', 'builder')
  const create = async () => { try { const w = await api.createWorkflow(name); nav(`/workflows/${w.id}`) } catch (e) { setErr((e as Error).message) } }
  const doImport = async (f: File) => { try { const w = await api.importJson(JSON.parse(await f.text())); nav(`/workflows/${w.id}`) } catch (e) { setErr((e as Error).message) } }
  if (loading && !data) return <Loading />
  return (
    <>
      <PageHeader title="Workflows" subtitle="Design, version and run automations." actions={builder && (
        <div className="flex flex-wrap gap-2">
          <input className="input w-56" placeholder="New workflow name" value={name} onChange={(e) => setName(e.target.value)} data-testid="new-name" />
          <button className="btn-primary" disabled={name.trim().length < 2} onClick={create} data-testid="create-workflow">Create</button>
          <button className="btn-secondary" onClick={() => file.current?.click()} data-testid="import-button">Import JSON</button>
          <input ref={file} type="file" accept="application/json" className="hidden" data-testid="import-file" onChange={(e) => e.target.files?.[0] && doImport(e.target.files[0])} />
        </div>)} />
      <ErrorBox message={error || err} />
      <Section title={`${data?.length ?? 0} workflows`}>
        <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="workflow-table"><thead><tr className="text-left text-slate-500"><th className="py-2">Name</th><th>Category</th><th>Trigger</th><th>Status</th><th>Version</th><th>Runs</th><th>Success</th></tr></thead>
          <tbody className="divide-y divide-slate-100">{data?.map((w) => (
            <tr key={w.id}><td className="py-2"><Link to={`/workflows/${w.id}`} className="font-medium text-indigo-700" data-testid={`wf-${w.name}`}>{w.name}</Link></td><td>{w.category}</td><td>{w.trigger}</td><td><Status s={w.status} /></td><td>v{w.version}</td><td>{w.runs}</td><td>{w.success_rate == null ? '—' : `${w.success_rate}%`}</td></tr>))}</tbody></table></div>
      </Section>
    </>
  )
}
