import { Area, Bar, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, AreaChart, BarChart } from 'recharts'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Kpi, Loading, PageHeader, Section } from '../components/ui'
import { money, num } from '../format'
import { useLoad } from '../state'

export default function Dashboard() {
  const { data: d, error, loading } = useLoad(api.dashboard)
  if (loading && !d) return <Loading />
  if (!d) return <ErrorBox message={error} />
  return (
    <>
      <PageHeader title="ROI & savings" subtitle={<>{d.organization.name} · last 8 weeks · labour cost {money(d.organization.hourly_cost)}/h</>} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-6" data-testid="kpis">
        <Kpi label="Runs" value={num(d.runs)} testId="kpi-runs" />
        <Kpi label="Success rate" value={d.success_rate == null ? '—' : `${d.success_rate}%`} testId="kpi-success" />
        <Kpi label="Hours saved" value={num(d.hours_saved)} hint={`≈ ${money(d.value_usd)}`} testId="kpi-hours" />
        <Kpi label="Cost per run" value={d.cost_per_run_usd == null ? '—' : `$${d.cost_per_run_usd.toFixed(4)}`} hint="estimated" />
        <Kpi label="Approval SLA" value={d.approval_sla.within_sla_pct == null ? '—' : `${d.approval_sla.within_sla_pct}%`} hint={`median ${d.approval_sla.median_hours ?? '—'} h · target ${d.organization.approval_sla_hours} h`} testId="kpi-sla" />
        <Kpi label="Needs attention" value={<span><Link to="/approvals" className="text-indigo-600">{d.approval_sla.pending}</Link> / <Link to="/dead-letters" className="text-rose-600">{d.open_dead_letters}</Link></span>} hint="pending approvals / dead letters" />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Runs per week" subtitle="Succeeded vs failed">
          <div className="h-64" data-testid="chart-runs"><ResponsiveContainer><BarChart data={d.weekly}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" fontSize={11} /><YAxis fontSize={11} /><Tooltip /><Legend />
            <Bar dataKey="succeeded" stackId="a" fill="#10b981" /><Bar dataKey="failed" stackId="a" fill="#f43f5e" /></BarChart></ResponsiveContainer></div>
        </Section>
        <Section title="Hours saved" subtitle="Weekly and cumulative">
          <div className="h-64" data-testid="chart-hours"><ResponsiveContainer><ComposedChart data={d.weekly}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" fontSize={11} /><YAxis fontSize={11} /><Tooltip /><Legend />
            <Bar dataKey="hours_saved" name="weekly hours" fill="#6366f1" /><Line dataKey="cumulative_hours" name="cumulative" stroke="#f59e0b" strokeWidth={2} /></ComposedChart></ResponsiveContainer></div>
        </Section>
        <Section title="Success rate" subtitle="% of finished runs">
          <div className="h-56"><ResponsiveContainer><LineChart data={d.weekly}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" fontSize={11} /><YAxis domain={[50, 100]} fontSize={11} /><Tooltip /><Line dataKey="success_rate" stroke="#10b981" strokeWidth={2} /></LineChart></ResponsiveContainer></div>
        </Section>
        <Section title="Cost per run" subtitle="Estimated AI tokens + compute (USD)">
          <div className="h-56"><ResponsiveContainer><AreaChart data={d.weekly}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week" fontSize={11} /><YAxis fontSize={11} /><Tooltip /><Area dataKey="cost_per_run" stroke="#a855f7" fill="#e9d5ff" /></AreaChart></ResponsiveContainer></div>
        </Section>
      </div>
      <Section title="Value by workflow">
        <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="wf-value"><thead><tr className="text-left text-slate-500"><th className="py-2">Workflow</th><th>Runs</th><th>Success</th><th>Hours saved</th><th>Value</th></tr></thead>
          <tbody className="divide-y divide-slate-100">{d.workflows.map((w) => <tr key={w.id}><td className="py-2"><Link className="font-medium text-indigo-700" to={`/workflows/${w.id}`}>{w.name}</Link></td><td>{w.runs}</td><td>{w.success_rate ?? '—'}%</td><td>{w.hours_saved}</td><td>{money(w.value_usd)}</td></tr>)}</tbody></table></div>
        <p className="mt-3 text-xs text-slate-500">{d.assumptions}</p>
      </Section>
    </>
  )
}
