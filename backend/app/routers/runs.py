"""Run history and timeline (PII-masked), replay, approval queue, dead letters, outbox and the ROI dashboard."""
from __future__ import annotations

import json
import statistics
from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import ApprovalTask, DeadLetter, Notification, Organization, StepRun, Workflow, WorkflowRun
from ..schemas import DecisionIn, NoteIn
from ..security import ANY, APPROVERS, BUILDERS, Actor, roles
from ..services import audit, engine, trace_export
from ..services.errors import AppError
from ..services.pii import mask

router = APIRouter(prefix="/api", tags=["runs"])


def _dur(a, b):
    return int((b - a).total_seconds() * 1000) if a and b else None


def run_view(r: WorkflowRun, names: dict) -> dict:
    return {"id": r.id, "workflow_id": r.workflow_id, "workflow_name": names.get(r.workflow_id, ""), "status": r.status,
            "trigger": r.trigger, "workflow_version": r.workflow_version, "created_at": r.created_at,
            "finished_at": r.finished_at, "duration_ms": _dur(r.started_at, r.finished_at), "error": r.error,
            "failed_node": r.failed_node, "cost_usd": r.cost_usd, "replay_of": r.replay_of, "steps_retained": r.steps_retained, "ai_tokens": r.ai_tokens}


def _names(s: Session, org_id: str) -> dict:
    return dict(s.execute(select(Workflow.id, Workflow.name).where(Workflow.org_id == org_id)).all())


def get_run(s: Session, actor: Actor, rid: int) -> WorkflowRun:
    r = s.get(WorkflowRun, rid)
    if r is None or r.org_id != actor.org_id:
        raise HTTPException(404, "Run not found")
    return r


@router.get("/runs")
def list_runs(status: str | None = None, workflow_id: int | None = None, limit: int = 50,
              actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    q = select(WorkflowRun).where(WorkflowRun.org_id == actor.org_id)
    if status:
        q = q.where(WorkflowRun.status == status)
    if workflow_id:
        q = q.where(WorkflowRun.workflow_id == workflow_id)
    rows = s.scalars(q.order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc()).limit(max(1, min(limit, 200)))).all()
    names = _names(s, actor.org_id)
    return [run_view(r, names) for r in rows]


def _trace_runs(s: Session, actor: Actor, runs: list[WorkflowRun]) -> list[dict]:
    org = s.get(Organization, actor.org_id)
    wfs = {w.id: w for w in s.scalars(select(Workflow).where(Workflow.org_id == actor.org_id))}
    ids = [r.id for r in runs]
    steps_by_run: dict[int, list] = defaultdict(list)
    approvals: dict = {}
    if ids:
        for st in s.scalars(select(StepRun).where(StepRun.run_id.in_(ids)).order_by(StepRun.run_id, StepRun.seq)):
            steps_by_run[st.run_id].append(st)
        for t in s.scalars(select(ApprovalTask).where(ApprovalTask.run_id.in_(ids))):
            approvals[(t.run_id, t.node_id)] = t
    return [trace_export.run_trace(r, wfs.get(r.workflow_id), steps_by_run.get(r.id, []), approvals, org.hourly_cost)
            for r in runs]


def _download(content: str, media: str, filename: str) -> Response:
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/runs/export")
def export_runs(format: str = Query("json", pattern="^(json|csv)$"), status: str | None = None,
                workflow_id: int | None = None, limit: int = Query(200, ge=1, le=1000),
                actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    """Agent execution trace & tool-call audit export for the organization's runs (JSON or CSV), PII-masked."""
    q = select(WorkflowRun).where(WorkflowRun.org_id == actor.org_id)
    if status:
        q = q.where(WorkflowRun.status == status)
    if workflow_id:
        q = q.where(WorkflowRun.workflow_id == workflow_id)
    runs = s.scalars(q.order_by(WorkflowRun.created_at.desc(), WorkflowRun.id.desc()).limit(limit)).all()
    traces = _trace_runs(s, actor, list(runs))
    if format == "csv":
        return _download(trace_export.export_csv(traces), "text/csv; charset=utf-8", "agent-execution-traces.csv")
    org = s.get(Organization, actor.org_id)
    doc = trace_export.build_export(org.name, org.hourly_cost,
                                    {"status": status, "workflow_id": workflow_id, "limit": limit}, traces, engine.now())
    return _download(json.dumps(doc, indent=2, default=str), "application/json", "agent-execution-traces.json")


@router.get("/runs/{rid}/trace")
def export_run_trace(rid: int, format: str = Query("json", pattern="^(json|csv)$"),
                     actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    """Step-by-step execution trace of one run (JSON or CSV), PII-masked."""
    r = get_run(s, actor, rid)
    traces = _trace_runs(s, actor, [r])
    if format == "csv":
        return _download(trace_export.export_csv(traces), "text/csv; charset=utf-8", f"run-{rid}-trace.csv")
    org = s.get(Organization, actor.org_id)
    doc = trace_export.build_export(org.name, org.hourly_cost, {"run_id": rid}, traces, engine.now())
    return _download(json.dumps(doc, indent=2, default=str), "application/json", f"run-{rid}-trace.json")


@router.get("/runs/{rid}")
def run_detail(rid: int, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    r = get_run(s, actor, rid)
    steps = s.scalars(select(StepRun).where(StepRun.run_id == r.id).order_by(StepRun.seq)).all()
    out = run_view(r, _names(s, actor.org_id))
    out["input"] = mask(r.input)
    out["definition"] = r.definition
    out["steps"] = [{"node_id": st.node_id, "node_type": st.node_type, "label": st.label, "status": st.status,
                     "attempts": st.attempts, "input": mask(st.input), "output": mask(st.output), "error": st.error,
                     "logs": st.logs, "handles": st.next_handles, "started_at": st.started_at, "finished_at": st.finished_at,
                     "duration_ms": st.duration_ms} for st in steps]
    out["can_replay"] = r.status == "failed" and r.steps_retained
    return out


@router.post("/runs/{rid}/replay", status_code=202)
def replay(rid: int, request: Request, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    old = get_run(s, actor, rid)
    if not old.steps_retained:
        raise AppError(409, "Step logs for this archived run are not retained, so it cannot be replayed")
    run = engine.create_replay(s, old, s.get(Workflow, old.workflow_id), actor.id)
    audit.record(s, actor.org_id, actor.id, "run.replay", "run", run.id, {"replay_of": old.id, "from_node": old.failed_node})
    s.commit()
    request.app.state.worker.enqueue(run.id)
    return {"run_id": run.id, "status": run.status, "replay_of": old.id, "from_node": old.failed_node}


def approval_view(t: ApprovalTask, names: dict) -> dict:
    return {"id": t.id, "run_id": t.run_id, "workflow_id": t.workflow_id, "workflow_name": names.get(t.workflow_id, ""),
            "node_id": t.node_id, "title": t.title, "instructions": t.instructions, "payload": mask(t.payload),
            "status": t.status, "due_at": t.due_at, "created_at": t.created_at, "decided_at": t.decided_at,
            "decided_by": t.decided_by, "comment": t.comment, "overdue": t.status == "pending" and t.due_at < engine.now()}


@router.get("/approvals")
def approvals(status: str = "pending", actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    q = select(ApprovalTask).where(ApprovalTask.org_id == actor.org_id)
    if status != "all":
        q = q.where(ApprovalTask.status == status)
    rows = s.scalars(q.order_by(ApprovalTask.created_at.desc()).limit(200)).all()
    names = _names(s, actor.org_id)
    return [approval_view(t, names) for t in rows]


@router.post("/approvals/{tid}/decide")
def decide(tid: int, body: DecisionIn, request: Request, actor: Actor = Depends(roles(*APPROVERS)),
           s: Session = Depends(get_session)):
    t = s.get(ApprovalTask, tid)
    if t is None or t.org_id != actor.org_id:
        raise HTTPException(404, "Approval not found")
    if t.status != "pending":
        raise AppError(409, f"Already {t.status}")
    t.status, t.comment, t.decided_by, t.decided_at = body.decision, body.comment, actor.id, engine.now()
    run = s.get(WorkflowRun, t.run_id)
    run.status = "queued"
    audit.record(s, actor.org_id, actor.id, f"approval.{body.decision}", "approval", t.id, {"run_id": t.run_id})
    s.commit()
    request.app.state.worker.enqueue(run.id)
    return approval_view(t, _names(s, actor.org_id))


@router.get("/dead-letters")
def dead_letters(status: str = "open", actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    q = select(DeadLetter).where(DeadLetter.org_id == actor.org_id)
    if status != "all":
        q = q.where(DeadLetter.status == status)
    names = _names(s, actor.org_id)
    return [{"id": d.id, "run_id": d.run_id, "workflow_id": d.workflow_id, "workflow_name": names.get(d.workflow_id, ""),
             "node_id": d.node_id, "error": d.error, "attempts": d.attempts, "payload": mask(d.payload), "status": d.status,
             "resolution_note": d.resolution_note, "created_at": d.created_at}
            for d in s.scalars(q.order_by(DeadLetter.id.desc()).limit(200))]


@router.post("/dead-letters/{did}/resolve")
def resolve_dead_letter(did: int, body: NoteIn, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    d = s.get(DeadLetter, did)
    if d is None or d.org_id != actor.org_id:
        raise HTTPException(404, "Dead letter not found")
    if d.status != "open":
        raise AppError(409, f"Already {d.status}")
    d.status, d.resolved_at, d.resolution_note = "resolved", engine.now(), body.note or "resolved manually"
    audit.record(s, actor.org_id, actor.id, "dead_letter.resolve", "dead_letter", d.id)
    s.commit()
    return {"id": d.id, "status": d.status}


@router.get("/notifications")
def notifications(actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    rows = s.scalars(select(Notification).where(Notification.org_id == actor.org_id).order_by(Notification.id.desc()).limit(100))
    return [{"id": n.id, "run_id": n.run_id, "channel": n.channel, "recipient": mask(n.recipient), "subject": mask(n.subject),
             "body": mask(n.body), "created_at": n.created_at, "delivered": False} for n in rows]


@router.get("/dashboard")
def dashboard(days: int = 56, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    org = s.get(Organization, actor.org_id)
    since = engine.now() - timedelta(days=max(7, min(days, 365)))
    wfs = {w.id: w for w in s.scalars(select(Workflow).where(Workflow.org_id == actor.org_id))}
    runs = s.scalars(select(WorkflowRun).where(WorkflowRun.org_id == actor.org_id, WorkflowRun.created_at >= since)).all()
    done = [r for r in runs if r.status in ("succeeded", "failed")]
    ok = [r for r in done if r.status == "succeeded"]
    hours = sum(wfs[r.workflow_id].manual_minutes_per_run for r in ok if r.workflow_id in wfs) / 60
    cost = sum(r.cost_usd for r in done)
    weekly: dict[str, dict] = defaultdict(lambda: {"succeeded": 0, "failed": 0, "hours_saved": 0.0, "cost": 0.0})
    for r in done:
        wk = (r.created_at - timedelta(days=r.created_at.weekday())).date().isoformat()
        weekly[wk][r.status] += 1
        weekly[wk]["cost"] += r.cost_usd
        if r.status == "succeeded" and r.workflow_id in wfs:
            weekly[wk]["hours_saved"] += wfs[r.workflow_id].manual_minutes_per_run / 60
    series, cum = [], 0.0
    for wk in sorted(weekly):
        w = weekly[wk]
        cum += w["hours_saved"]
        n = w["succeeded"] + w["failed"]
        series.append({"week": wk, "succeeded": w["succeeded"], "failed": w["failed"], "hours_saved": round(w["hours_saved"], 1),
                       "cumulative_hours": round(cum, 1), "success_rate": round(w["succeeded"] / n * 100, 1) if n else None,
                       "cost_per_run": round(w["cost"] / n, 4) if n else None})
    tasks = s.scalars(select(ApprovalTask).where(ApprovalTask.org_id == actor.org_id, ApprovalTask.created_at >= since)).all()
    decided = [t for t in tasks if t.decided_at]
    waits = [(t.decided_at - t.created_at).total_seconds() / 3600 for t in decided]
    within = [t for t in decided if t.decided_at <= t.due_at]
    per_wf = []
    for wid, w in wfs.items():
        rs = [r for r in done if r.workflow_id == wid]
        oks = sum(r.status == "succeeded" for r in rs)
        per_wf.append({"id": wid, "name": w.name, "status": w.status, "runs": len(rs),
                       "success_rate": round(oks / len(rs) * 100, 1) if rs else None,
                       "hours_saved": round(oks * w.manual_minutes_per_run / 60, 1),
                       "value_usd": round(oks * w.manual_minutes_per_run / 60 * org.hourly_cost)})
    per_wf.sort(key=lambda x: -x["hours_saved"])
    return {"organization": {"id": org.id, "name": org.name, "industry": org.industry, "hourly_cost": org.hourly_cost,
                             "approval_sla_hours": org.approval_sla_hours},
            "window_days": days, "runs": len(done), "succeeded": len(ok),
            "success_rate": round(len(ok) / len(done) * 100, 1) if done else None,
            "hours_saved": round(hours, 1), "value_usd": round(hours * org.hourly_cost),
            "cost_total_usd": round(cost, 2), "cost_per_run_usd": round(cost / len(done), 4) if done else None,
            "approval_sla": {"decided": len(decided), "median_hours": round(statistics.median(waits), 1) if waits else None,
                             "within_sla_pct": round(len(within) / len(decided) * 100, 1) if decided else None,
                             "pending": s.query(ApprovalTask).filter_by(org_id=actor.org_id, status="pending").count()},
            "open_dead_letters": s.query(DeadLetter).filter_by(org_id=actor.org_id, status="open").count(),
            "active_workflows": sum(w.status == "active" for w in wfs.values()),
            "weekly": series, "workflows": per_wf,
            "assumptions": "Hours saved = successful runs x the workflow's manual minutes per run. Cost per run = "
                           "estimated AI tokens x price + a flat compute estimate. All figures are synthetic."}
