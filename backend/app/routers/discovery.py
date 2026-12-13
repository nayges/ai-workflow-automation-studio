"""Process discovery: event-log datasets, mining results and draft workflows generated from a variant."""
import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Organization, ProcessDataset, ProcessEvent, Workflow
from ..schemas import DatasetIn, DraftIn
from ..security import ANY, BUILDERS, Actor, roles
from ..services import audit, discovery
from ..services.errors import AppError

router = APIRouter(prefix="/api/discovery", tags=["discovery"])


def _ds(s: Session, actor: Actor, did: int) -> ProcessDataset:
    d = s.get(ProcessDataset, did)
    if d is None or d.org_id != actor.org_id:
        raise HTTPException(404, "Dataset not found")
    return d


def _events(s: Session, d: ProcessDataset) -> list[dict]:
    return [{"case_id": e.case_id, "activity": e.activity, "timestamp": e.timestamp, "resource": e.resource}
            for e in s.scalars(select(ProcessEvent).where(ProcessEvent.dataset_id == d.id))]


@router.get("/datasets")
def datasets(actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    return [{"id": d.id, "name": d.name, "source": d.source, "events": d.event_count, "cases": d.case_count, "created_at": d.created_at}
            for d in s.scalars(select(ProcessDataset).where(ProcessDataset.org_id == actor.org_id).order_by(ProcessDataset.id))]


@router.post("/datasets", status_code=201)
def upload(body: DatasetIn, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    rows = discovery.parse_csv(body.csv)
    if s.scalar(select(ProcessDataset.id).where(ProcessDataset.org_id == actor.org_id, ProcessDataset.name == body.name)):
        raise AppError(409, "A dataset with this name already exists")
    d = ProcessDataset(org_id=actor.org_id, name=body.name, source="upload", event_count=len(rows),
                       case_count=len({r["case_id"] for r in rows}), created_by=actor.id)
    s.add(d)
    s.flush()
    s.bulk_insert_mappings(ProcessEvent, [{**r, "dataset_id": d.id} for r in rows])
    audit.record(s, actor.org_id, actor.id, "discovery.upload", "dataset", d.id, {"events": len(rows)})
    s.commit()
    return {"id": d.id, "name": d.name, "events": d.event_count, "cases": d.case_count}


@router.get("/datasets/{did}/analysis")
def analysis(did: int, actor: Actor = Depends(roles(*ANY)), s: Session = Depends(get_session)):
    d = _ds(s, actor, did)
    org = s.get(Organization, actor.org_id)
    return {"dataset": {"id": d.id, "name": d.name}, **discovery.analyze(_events(s, d), org.hourly_cost)}


@router.post("/datasets/{did}/draft-workflow", status_code=201)
def draft(did: int, body: DraftIn, actor: Actor = Depends(roles(*BUILDERS)), s: Session = Depends(get_session)):
    d = _ds(s, actor, did)
    org = s.get(Organization, actor.org_id)
    result = discovery.analyze(_events(s, d), org.hourly_cost)
    variants = result["variants"]
    if body.variant_rank > len(variants):
        raise AppError(422, "No such variant")
    v = variants[body.variant_rank - 1]
    name = (body.name or f"{d.name} - automated (variant {v['rank']})")[:110]
    if s.scalar(select(Workflow.id).where(Workflow.org_id == actor.org_id, Workflow.name == name)):
        name = f"{name} {secrets.token_hex(2)}"
    wf = Workflow(org_id=actor.org_id, name=name, description=f"Draft generated from process discovery: {' > '.join(v['path'])}",
                  category="Discovered", definition=discovery.draft_from_variant(name, v["path"]), status="draft",
                  webhook_secret=secrets.token_urlsafe(32), created_by=actor.id,
                  manual_minutes_per_run=sum(discovery.classify_activity(a)[1] for a in v["path"]))
    s.add(wf)
    s.flush()
    audit.record(s, actor.org_id, actor.id, "discovery.draft_workflow", "workflow", wf.id, {"dataset": d.id, "variant": v["rank"]})
    s.commit()
    return {"workflow_id": wf.id, "name": wf.name, "nodes": len(wf.definition["nodes"])}
