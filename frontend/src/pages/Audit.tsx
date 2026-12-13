import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section } from '../components/ui'
import { when } from '../format'
import { can, useApp, useLoad } from '../state'

export default function Audit() {
  const { me } = useApp()
  const allowed = can(me, 'admin')
  const { data, error, loading } = useLoad(() => (allowed ? api.audit() : Promise.resolve([])), [allowed])
  if (!allowed) return <ErrorBox message="The audit log is visible to admins only." />
  if (loading && !data) return <Loading />
  return (
    <>
      <PageHeader title="Audit log" subtitle="Who changed, ran, approved, exported or viewed secrets — scoped to your organization." />
      <ErrorBox message={error} />
      <Section title={`Latest ${data?.length ?? 0} events`}><div className="overflow-x-auto"><table className="w-full text-sm" data-testid="audit-table"><thead><tr className="text-left text-slate-500"><th className="py-2">When</th><th>Actor</th><th>Action</th><th>Entity</th></tr></thead>
        <tbody className="divide-y divide-slate-100">{data?.map((e) => <tr key={e.id}><td className="py-2">{when(e.at)}</td><td>{e.actor_id ?? 'webhook'}</td><td className="font-mono text-xs">{e.action}</td><td>{e.entity_type} #{e.entity_id}</td></tr>)}</tbody></table></div></Section>
    </>
  )
}
