import { addEdge, Background, Controls, Handle, MiniMap, Position, ReactFlow, ReactFlowProvider, useEdgesState, useNodesState, useReactFlow, type Connection, type Edge, type Node, type NodeProps } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useCallback, useEffect, useState, type DragEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Status } from '../components/ui'
import { DEFAULT_CONFIG, HANDLES, NODE_META } from '../format'
import { can, useApp } from '../state'
import type { Definition, Json, Workflow } from '../types'

type NData = { label: string; type: string; config: Record<string, Json> }
const HANDLE_COLOR: Record<string, string> = { out: '#64748b', true: '#10b981', false: '#f43f5e', error: '#ef4444', approved: '#10b981', rejected: '#f43f5e' }

function StepNode({ data, selected }: NodeProps<Node<NData>>) {
  const m = NODE_META[data.type]
  const hs = HANDLES[data.type] ?? ['out']
  return (
    <div className={`min-w-[170px] rounded-lg border-2 bg-white px-3 py-2 text-xs shadow-sm ${selected ? 'ring-2 ring-indigo-400' : ''}`} style={{ borderColor: m?.color }} data-testid={`node-${data.label}`}>
      {data.type !== 'trigger' && <Handle type="target" position={Position.Left} />}
      <div className="flex items-center gap-1 font-semibold" style={{ color: m?.color }}><span>{m?.icon}</span>{m?.label}</div>
      <div className="mt-0.5 font-medium text-slate-800">{data.label}</div>
      <div className="mt-1 flex flex-col items-end gap-1">
        {hs.map((h) => (
          <div key={h} className="relative pr-2 text-[10px] text-slate-500">{h}
            <Handle type="source" id={h} position={Position.Right} style={{ top: '50%', right: -14, background: HANDLE_COLOR[h] }} data-testid={`handle-${data.label}-${h}`} />
          </div>))}
      </div>
    </div>
  )
}
const nodeTypes = { step: StepNode }

const toFlow = (d: Definition): { nodes: Node<NData>[]; edges: Edge[] } => ({
  nodes: d.nodes.map((n) => ({ id: n.id, type: 'step', position: n.position ?? { x: 0, y: 0 }, data: { label: n.label ?? n.id, type: n.type, config: n.config ?? {} } })),
  edges: d.edges.map((e) => ({ id: e.id ?? `${e.source}-${e.target}`, source: e.source, target: e.target, sourceHandle: e.handle ?? 'out', label: e.handle && e.handle !== 'out' ? e.handle : undefined, style: { stroke: HANDLE_COLOR[e.handle ?? 'out'] } })),
})
const fromFlow = (nodes: Node<NData>[], edges: Edge[]): Definition => ({
  nodes: nodes.map((n) => ({ id: n.id, type: n.data.type, label: n.data.label, position: { x: Math.round(n.position.x), y: Math.round(n.position.y) }, config: n.data.config })),
  edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, handle: e.sourceHandle ?? 'out' })),
})

function download(name: string, obj: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a'); a.href = url; a.download = name; a.click(); URL.revokeObjectURL(url)
}

function Canvas({ wf, onSaved }: { wf: Workflow; onSaved: (w: Workflow) => void }) {
  const { me, theme } = useApp()
  const nav = useNavigate()
  const editable = can(me, 'admin', 'builder')
  const init = toFlow(wf.definition!)
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<NData>>(init.nodes)
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(init.edges)
  const [sel, setSel] = useState<string | null>(null)
  const [cfgText, setCfgText] = useState('')
  const [issues, setIssues] = useState<string[]>(wf.issues ?? [])
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [input, setInput] = useState('{\n  "text": "Invoice INV-1001 total $980.00 from ap@vendor.example"\n}')
  const { screenToFlowPosition } = useReactFlow()
  const selected = nodes.find((n) => n.id === sel)
  useEffect(() => { if (selected) setCfgText(JSON.stringify(selected.data.config, null, 2)) }, [sel]) // eslint-disable-line react-hooks/exhaustive-deps

  const onConnect = useCallback((c: Connection) => setEdges((es) => addEdge({ ...c, id: `e-${c.source}-${c.target}-${c.sourceHandle ?? 'out'}`, label: c.sourceHandle && c.sourceHandle !== 'out' ? c.sourceHandle : undefined, style: { stroke: HANDLE_COLOR[c.sourceHandle ?? 'out'] } }, es)), [setEdges])
  const addNode = (type: string, pos?: { x: number; y: number }) => {
    let i = 1; while (nodes.some((n) => n.id === `${type}${i}`)) i++
    const id = `${type}${i}`
    const maxX = Math.max(0, ...nodes.map((n) => n.position.x))
    setNodes((ns) => [...ns, { id, type: 'step', position: pos ?? { x: maxX + 240, y: 100 }, data: { label: `${NODE_META[type].label} ${i}`, type, config: structuredClone(DEFAULT_CONFIG[type]) as Record<string, Json> } }])
    setSel(id)
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); const t = e.dataTransfer.getData('application/wf-node'); if (t) addNode(t, screenToFlowPosition({ x: e.clientX, y: e.clientY })) }
  const applyCfg = () => {
    try { const c = JSON.parse(cfgText); setNodes((ns) => ns.map((n) => (n.id === sel ? { ...n, data: { ...n.data, config: c } } : n))); setErr('') } catch { setErr('Config is not valid JSON') }
  }
  const def = () => fromFlow(nodes, edges)
  const wrap = async (f: () => Promise<void>) => { setErr(''); setMsg(''); try { await f() } catch (e) { setErr((e as Error).message) } }
  const save = () => wrap(async () => { const w = await api.updateWorkflow(wf.id, { definition: def() }); setIssues(w.issues ?? []); onSaved(w); setMsg(`Saved as version ${w.version}`) })
  const validate = () => wrap(async () => { const r = await api.validate(def()); setIssues(r.issues); setMsg(r.valid ? 'Definition is valid ✔' : '') })
  const toggle = () => wrap(async () => { const w = await api.updateWorkflow(wf.id, { definition: def(), status: wf.status === 'active' ? 'draft' : 'active' }); onSaved(w); setMsg(`Workflow is now ${w.status}`) })
  const run = () => wrap(async () => { await api.updateWorkflow(wf.id, { definition: def() }); const r = await api.run(wf.id, JSON.parse(input)); nav(`/runs/${r.run_id}`) })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {editable && <><button className="btn-primary" onClick={save} data-testid="save">Save</button><button className="btn-secondary" onClick={validate} data-testid="validate">Validate</button>
          <button className="btn-secondary" onClick={toggle} data-testid="toggle-active">{wf.status === 'active' ? 'Deactivate' : 'Activate'}</button></>}
        <button className="btn-secondary" onClick={() => wrap(async () => download(`${wf.name}.wfstudio.json`, await api.exportJson(wf.id)))} data-testid="export-json">Export JSON</button>
        <button className="btn-secondary" onClick={() => wrap(async () => download(`${wf.name}.n8n.json`, await api.exportN8n(wf.id)))} data-testid="export-n8n">Export n8n</button>
        <Link className="btn-secondary" to={`/runs?workflow_id=${wf.id}`}>Runs</Link>
        {msg && <span className="text-sm text-emerald-700" data-testid="builder-msg">{msg}</span>}
      </div>
      <ErrorBox message={err} />
      {issues.length > 0 && <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="issues"><strong>Validation issues:</strong><ul className="ml-5 list-disc">{issues.map((i) => <li key={i}>{i}</li>)}</ul></div>}
      <div className="grid gap-4 xl:grid-cols-[180px_1fr_300px]">
        {editable ? (
          <div className="card space-y-2 p-3" data-testid="palette"><div className="text-xs font-semibold uppercase text-slate-500">Drag or click to add</div>
            {Object.entries(NODE_META).filter(([k]) => k !== 'trigger').map(([k, m]) => (
              <div key={k} draggable onDragStart={(e) => e.dataTransfer.setData('application/wf-node', k)} onClick={() => addNode(k)} data-testid={`palette-${k}`}
                className="cursor-grab rounded-lg border-l-4 bg-slate-50 px-2 py-1.5 text-sm text-slate-800 hover:bg-slate-100" style={{ borderColor: m.color }}>{m.icon} {m.label}</div>))}
          </div>) : <div className="card p-3 text-sm text-slate-500">Read-only: your role cannot edit workflows.</div>}
        <div className="card h-[560px] p-0" data-testid="canvas" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect}
            onNodeClick={(_, n) => setSel(n.id)} onPaneClick={() => setSel(null)} nodesDraggable={editable} nodesConnectable={editable} colorMode={theme} fitView fitViewOptions={{ padding: 0.05 }} deleteKeyCode={editable ? ['Backspace', 'Delete'] : null}>
            <Background /><Controls /><MiniMap pannable zoomable style={{ width: 140, height: 90 }} />
          </ReactFlow>
        </div>
        <div className="space-y-4">
          <div className="card space-y-2 p-4" data-testid="inspector">
            <div className="text-xs font-semibold uppercase text-slate-500">Step settings</div>
            {selected ? <>
              <label className="label" htmlFor="node-label">Label</label>
              <input id="node-label" className="input" value={selected.data.label} disabled={!editable} data-testid="node-label" onChange={(e) => setNodes((ns) => ns.map((n) => (n.id === sel ? { ...n, data: { ...n.data, label: e.target.value } } : n)))} />
              <label className="label" htmlFor="node-config">Config (JSON)</label>
              <textarea id="node-config" className="input h-44 font-mono text-xs" value={cfgText} disabled={!editable} onChange={(e) => setCfgText(e.target.value)} data-testid="node-config" />
              {editable && <div className="flex gap-2"><button className="btn-secondary px-3 py-1.5" onClick={applyCfg} data-testid="apply-config">Apply</button>
                {selected.data.type !== 'trigger' && <button className="btn-secondary px-3 py-1.5 text-rose-700" onClick={() => { setNodes((ns) => ns.filter((n) => n.id !== sel)); setEdges((es) => es.filter((e) => e.source !== sel && e.target !== sel)); setSel(null) }}>Delete step</button>}</div>}
              <p className="text-xs text-slate-500">Expressions: <code>trigger.amount &gt; 100</code>, <code>steps.extract.amount</code>; templates: <code>{'{{ trigger.name }}'}</code>.</p>
            </> : <p className="text-sm text-slate-500">Select a step on the canvas to edit it. Connect a step's coloured outputs (true/false, approved/rejected, error) to build branches.</p>}
          </div>
          {editable && <div className="card space-y-2 p-4"><div className="text-xs font-semibold uppercase text-slate-500">Test run</div>
            <textarea className="input h-28 font-mono text-xs" value={input} onChange={(e) => setInput(e.target.value)} data-testid="run-input" aria-label="Run input JSON" />
            <button className="btn-primary w-full justify-center" onClick={run} data-testid="run-now">Save &amp; run</button></div>}
        </div>
      </div>
    </div>
  )
}

export default function Builder() {
  const { id } = useParams()
  const [wf, setWf] = useState<Workflow | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.workflow(Number(id)).then(setWf).catch((e) => setErr(e.message)) }, [id])
  if (err) return <ErrorBox message={err} />
  if (!wf) return <Loading />
  return (
    <>
      <PageHeader title={wf.name} subtitle={<span className="flex flex-wrap items-center gap-2"><Status s={wf.status} testId="wf-status" /> v{wf.version} · {wf.category} · trigger: {wf.trigger} · {wf.description}</span>} />
      <ReactFlowProvider><Canvas key={wf.id} wf={wf} onSaved={setWf} /></ReactFlowProvider>
    </>
  )
}
