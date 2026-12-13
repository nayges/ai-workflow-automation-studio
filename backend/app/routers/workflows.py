"""Workflows: CRUD, validation, templates, JSON / n8n export, import, manual runs and signed webhooks."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_session
from ..models import Workflow, WorkflowRun
from ..schemas import ImportIn, RunIn, WorkflowIn, WorkflowPatch
from ..security import ANY, BUILDERS, Actor, roles
from ..services import audit, engine, n8n
from ..services.errors import AppError
from ..services.templates import BY_KEY, TEMPLATES

router = APIRouter(prefix="/api", tags=["workflows"])
EXPORT_FORMAT = "wfstudio/v1"
BLANK = {"nodes": [{"id": "trigger", "type": "trigger", "label": "Manual trigger", "position": {"x": 0, "y": 100},
                    "config": {"kind": "manual"}}], "edges": []}


def get_wf(s: Session, actor: Actor, wid: int) -> Workflow:
    wf = s.get(Workflow, wid)
    if wf is None or wf.org_id != actor.org_id:  # other tenants' workflows are indistinguishable from missing ones
        raise HTTPException(404, "Workflow not found")
    return wf


def view(wf: Workflow, s: Session | None = None, full: bool = True) -> dict:
    out = {"id": wf.id, "name": wf.name, "description": wf.description, "category": wf.category, "status": wf.status,
           "version": wf.version, "template_key": wf.template_key, "manual_minutes_per_run": wf.manual_minutes_per_run,
           "trigger": next((n.get("config", {}).get("kind", "manual") for n in wf.definition.get("nodes", []) if n.get("type") == "trigger"), None),
           "node_count": len(wf.definition.get("nodes", [])), "updated_at": wf.updated_at}
    if full:
        out["definition"] = wf.definition
        out["issues"] = engine.validate(wf.definition)
    if s is not None:
        rows = s.execute(select(WorkflowRun.status, func.count()).where(WorkflowRun.workflow_id == wf.id)
                         .group_by(WorkflowRun.status)).all()
        counts = dict(rows)
        done = counts.get("succeeded", 0) + counts.get("failed", 0)
        out["runs"] = sum(counts.values())
        out["success_rate"] = round(counts.get("succeeded", 0) / done * 100, 1) if done else None
    return out


def _check_def(defn: dict) -> None:
    issues = engine.validate(defn)
    if issues:
        raise AppError(422, "Workflow definition is invalid", [{"detail": i} for i in issues])


@router.get("/workflows")
def list_workflows(actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    wfs = s.scalars(select(Workflow).where(Workflow.org_id == actor.org_id).order_by(Workflow.name)).all()
    return [view(w, s, full=False) for w in wfs]


@router.post("/workflows", status_code=201)
def create_workflow(body: WorkflowIn, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    defn = body.definition or BLANK
    _check_def(defn)
    wf = Workflow(org_id=actor.org_id, name=body.name.strip(), description=body.description, category=body.category,
                  definition=defn, manual_minutes_per_run=body.manual_minutes_per_run,
                  webhook_secret=secrets.token_urlsafe(32), created_by=actor.id)
    s.add(wf)
    s.flush()
    audit.record(s, actor.org_id, actor.id, "workflow.create", "workflow", wf.id, {"name": wf.name})
    s.commit()
    return view(wf, s)


@router.get("/workflows/{wid}")
def get_workflow(wid: int, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    return view(get_wf(s, actor, wid), s)


@router.patch("/workflows/{wid}")
def update_workflow(wid: int, body: WorkflowPatch, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    changes = body.model_dump(exclude_none=True)
    if "definition" in changes:
        if changes["definition"] != wf.definition:
            wf.version += 1
        wf.definition = changes.pop("definition")
    if changes.get("status") == "active":
        _check_def(wf.definition)
    for k, v in changes.items():
        setattr(wf, k, v)
    wf.updated_at = engine.now()
    audit.record(s, actor.org_id, actor.id, "workflow.update", "workflow", wf.id, {"fields": sorted(body.model_dump(exclude_none=True)), "version": wf.version})
    s.commit()
    return view(wf, s)


@router.post("/workflows/validate")
def validate_definition(body: dict, actor: Actor = Depends(roles(*ANY))):
    issues = engine.validate(body.get("definition", body))
    return {"valid": not issues, "issues": issues}


@router.get("/templates")
def templates(actor: Actor = Depends(roles(*ANY))):
    return [{k: t[k] for k in ("key", "name", "category", "description", "manual_minutes_per_run", "sample_input")}
            | {"node_types": sorted({n["type"] for n in t["definition"]["nodes"]}), "node_count": len(t["definition"]["nodes"]),
               "definition": t["definition"]} for t in TEMPLATES]


@router.post("/templates/{key}/use", status_code=201)
def use_template(key: str, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    t = BY_KEY.get(key)
    if t is None:
        raise HTTPException(404, "Template not found")
    base, name, i = t["name"], t["name"], 1
    while s.scalar(select(Workflow.id).where(Workflow.org_id == actor.org_id, Workflow.name == name)):
        i += 1
        name = f"{base} ({i})"
    wf = Workflow(org_id=actor.org_id, name=name, description=t["description"], category=t["category"],
                  definition=t["definition"], template_key=key, manual_minutes_per_run=t["manual_minutes_per_run"],
                  webhook_secret=secrets.token_urlsafe(32), created_by=actor.id)
    s.add(wf)
    s.flush()
    audit.record(s, actor.org_id, actor.id, "workflow.create_from_template", "workflow", wf.id, {"template": key})
    s.commit()
    return view(wf, s)


@router.get("/workflows/{wid}/export")
def export_json(wid: int, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    audit.record(s, actor.org_id, actor.id, "workflow.export", "workflow", wf.id, {"format": EXPORT_FORMAT})
    s.commit()
    return {"format": EXPORT_FORMAT, "workflow": {"name": wf.name, "description": wf.description, "category": wf.category,
                                                  "manual_minutes_per_run": wf.manual_minutes_per_run, "definition": wf.definition}}


@router.get("/workflows/{wid}/export/n8n")
def export_n8n(wid: int, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    audit.record(s, actor.org_id, actor.id, "workflow.export", "workflow", wf.id, {"format": "n8n"})
    s.commit()
    return n8n.export_n8n(wf.name, wf.definition)


@router.post("/workflows/import", status_code=201)
def import_workflow(body: ImportIn, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    doc = body.document
    if doc.get("format") != EXPORT_FORMAT or not isinstance(doc.get("workflow"), dict):
        raise AppError(422, f"Unsupported document: expected format '{EXPORT_FORMAT}'")
    w = doc["workflow"]
    defn = w.get("definition")
    _check_def(defn)
    name = (body.name or str(w.get("name") or "Imported workflow"))[:110]
    if s.scalar(select(Workflow.id).where(Workflow.org_id == actor.org_id, Workflow.name == name)):
        name = f"{name} (imported)"
    wf = Workflow(org_id=actor.org_id, name=name, description=str(w.get("description", ""))[:2000],
                  category=str(w.get("category", "general"))[:60], definition=defn,
                  manual_minutes_per_run=float(w.get("manual_minutes_per_run") or 10),
                  webhook_secret=secrets.token_urlsafe(32), created_by=actor.id)
    s.add(wf)
    s.flush()
    audit.record(s, actor.org_id, actor.id, "workflow.import", "workflow", wf.id, {"name": name})
    s.commit()
    return view(wf, s)


@router.post("/workflows/{wid}/run", status_code=202)
def run_workflow(wid: int, body: RunIn, request: Request, idempotency_key: str | None = Header(default=None, max_length=120),
                 actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    if wf.status == "archived":
        raise AppError(409, "Archived workflows cannot run")
    run, dup = engine.create_run(s, wf, "manual", body.input, actor.id, idempotency_key)
    if not dup:
        audit.record(s, actor.org_id, actor.id, "run.start", "run", run.id, {"workflow_id": wf.id, "trigger": "manual"})
        s.commit()
        request.app.state.worker.enqueue(run.id)
    return {"run_id": run.id, "status": run.status, "deduplicated": dup}


@router.get("/workflows/{wid}/webhook")
def webhook_info(wid: int, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    audit.record(s, actor.org_id, actor.id, "webhook.secret_viewed", "workflow", wf.id)
    s.commit()
    return {"url": f"/api/hooks/{wf.id}", "secret": wf.webhook_secret, "signature_header": "X-Signature",
            "timestamp_header": "X-Timestamp", "scheme": "hex(HMAC-SHA256(secret, f'{timestamp}.{raw_body}'))"}


@router.post("/workflows/{wid}/webhook/rotate")
def rotate_secret(wid: int, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    wf = get_wf(s, actor, wid)
    wf.webhook_secret = secrets.token_urlsafe(32)
    audit.record(s, actor.org_id, actor.id, "webhook.secret_rotated", "workflow", wf.id)
    s.commit()
    return {"rotated": True}


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


@router.post("/hooks/{wid}", status_code=202, tags=["webhooks"])
async def inbound_webhook(wid: int, request: Request, x_signature: str | None = Header(default=None),
                          x_timestamp: str | None = Header(default=None), idempotency_key: str | None = Header(default=None, max_length=120),
                          settings: Settings = Depends(get_settings), s: Session = Depends(get_session)):
    raw = await request.body()
    wf = s.get(Workflow, wid)
    # The same 401 for unknown workflows and bad signatures, so the endpoint does not reveal which ids exist.
    if wf is None or not x_signature or not x_timestamp or not x_timestamp.isdigit():
        raise HTTPException(401, "Invalid signature")
    if abs(time.time() - int(x_timestamp)) > settings.webhook_tolerance_s:
        raise HTTPException(401, "Timestamp outside the allowed window")
    expected = sign(wf.webhook_secret, x_timestamp, raw)
    if not hmac.compare_digest(expected, x_signature.removeprefix("sha256=")):
        raise HTTPException(401, "Invalid signature")
    if wf.status != "active":
        raise AppError(409, "Workflow is not active")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError as exc:
        raise AppError(422, "Body must be JSON") from exc
    if not isinstance(payload, dict):
        raise AppError(422, "Body must be a JSON object")
    run, dup = engine.create_run(s, wf, "webhook", payload, None, idempotency_key)
    if not dup:
        audit.record(s, wf.org_id, None, "run.start", "run", run.id, {"workflow_id": wf.id, "trigger": "webhook"})
        s.commit()
        request.app.state.worker.enqueue(run.id)
    return {"run_id": run.id, "status": run.status, "deduplicated": dup}
