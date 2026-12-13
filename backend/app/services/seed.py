"""Deterministic FICTIONAL demo data: three companies, their workflows, run history, approvals and event logs."""
from __future__ import annotations

import random
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ApprovalTask, Organization, ProcessDataset, ProcessEvent, User, Workflow, WorkflowRun
from . import engine
from .templates import BY_KEY

ANCHOR = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
ORGS = [
    {"id": "harborline", "name": "Harborline Logistics", "industry": "Logistics", "employees": 1200, "hourly_cost": 42,
     "description": "Freight forwarder automating back-office paperwork.",
     "templates": ["invoice-intake", "support-triage", "weekly-report", "employee-onboarding"], "volume": 1.4,
     "people": [("Maya Castillo", "admin", "Head of Automation"), ("Theo Grant", "builder", "Automation Engineer"),
                ("Ines Duarte", "approver", "AP Manager"), ("Sam Kowalski", "viewer", "CFO")]},
    {"id": "pinecrest", "name": "Pinecrest Health Partners", "industry": "Healthcare", "employees": 2600, "hourly_cost": 55,
     "description": "Clinic network digitizing patient-intake and HR processes.",
     "templates": ["employee-onboarding", "contract-review", "support-triage"], "volume": 0.9,
     "people": [("Dr. Lena Okoye", "admin", "COO"), ("Ravi Menon", "builder", "Process Analyst"),
                ("Claire Dubois", "approver", "Legal Counsel"), ("Owen Price", "viewer", "Board Member")]},
    {"id": "veridian", "name": "Veridian Fintech", "industry": "Financial services", "employees": 480, "hourly_cost": 68,
     "description": "Digital lender running revenue operations on automation.",
     "templates": ["lead-routing", "invoice-intake", "contract-review", "weekly-report", "support-triage"], "volume": 2.0,
     "people": [("Aisha Rahman", "admin", "VP Operations"), ("Leo Fischer", "builder", "RevOps Engineer"),
                ("Hana Sato", "approver", "Finance Controller"), ("Marco Bianchi", "viewer", "Investor Relations")]},
]
PROCESS = {
    "harborline": ("Freight invoice handling", ["Receive invoice", "Enter invoice in ERP", "Check PO match", "Approve payment", "Send remittance"]),
    "pinecrest": ("Patient referral intake", ["Receive referral", "Verify insurance", "Enter patient record", "Triage referral", "Notify clinic"]),
    "veridian": ("Loan application review", ["Receive application", "Extract applicant data", "Verify identity", "Review credit", "Approve loan", "Send offer"]),
}


def persona_id(org_id: str, role: str) -> str:
    return f"{org_id}-{role}"


def _event_log(org_id: str, rng: random.Random) -> list[dict]:
    _, acts = PROCESS[org_id]
    rows, start = [], ANCHOR - timedelta(days=60)
    for c in range(240):
        t = start + timedelta(hours=rng.uniform(0, 60 * 24 - 120))
        path = list(acts)
        if rng.random() < 0.22:  # rework loop on the validation step
            path.insert(3, path[2])
        if rng.random() < 0.12:
            path.pop(-2)
        for a in path:
            wait = rng.uniform(0.1, 1.5)
            if "Approve" in a or "Review" in a:
                wait += rng.uniform(4, 30)  # the approval bottleneck
            t += timedelta(hours=wait)
            rows.append({"case_id": f"C-{c + 1:04d}", "activity": a, "timestamp": t,
                         "resource": rng.choice(["clerk-1", "clerk-2", "clerk-3", "lead-1", "bot-1"])})
    return rows


def ensure_demo(s: Session) -> bool:
    if s.scalar(select(Organization.id).limit(1)):
        return False
    base = get_settings()
    fast = base.model_copy(update={"retry_backoff_scale": 0.0, "delay_scale": 0.0})
    rng = random.Random(42)
    for o in ORGS:
        s.add(Organization(id=o["id"], name=o["name"], industry=o["industry"], employees=o["employees"],
                           description=o["description"], hourly_cost=o["hourly_cost"]))
        s.flush()
        for name, role, title in o["people"]:
            slug = name.lower().replace("dr. ", "").replace(" ", ".")
            s.add(User(id=persona_id(o["id"], role), org_id=o["id"], email=f"{slug}@{o['id']}.example", name=name,
                       role=role, title=title))
        s.flush()
        wfs = []
        for key in o["templates"]:
            t = BY_KEY[key]
            wf = Workflow(org_id=o["id"], name=t["name"], description=t["description"], category=t["category"],
                          status="active", definition=t["definition"], template_key=key,
                          manual_minutes_per_run=t["manual_minutes_per_run"], webhook_secret=secrets.token_urlsafe(32),
                          created_by=persona_id(o["id"], "builder"), created_at=ANCHOR - timedelta(days=70))
            s.add(wf)
            wfs.append((wf, t))
        legacy = Workflow(org_id=o["id"], name="Legacy ERP vendor sync", category="Finance", status="active",
                          description="Nightly vendor sync against the legacy ERP (currently failing: outage simulation).",
                          definition={"nodes": [
                              {"id": "trigger", "type": "trigger", "label": "Manual", "position": {"x": 0, "y": 80}, "config": {"kind": "manual"}},
                              {"id": "fetch", "type": "http", "label": "Fetch vendors", "position": {"x": 240, "y": 80},
                               "config": {"method": "GET", "url": "https://vendors.example/api/list", "retries": 1}},
                              {"id": "push", "type": "http", "label": "Push to legacy ERP", "position": {"x": 480, "y": 80},
                               "config": {"method": "POST", "url": "https://legacy-erp.example/api/down", "retries": 2, "backoff_s": 1}},
                              {"id": "notify", "type": "notify", "label": "Report", "position": {"x": 720, "y": 80},
                               "config": {"channel": "email", "to": "finance-ops@company.example", "message": "Vendor sync done"}}],
                              "edges": [{"id": "e1", "source": "trigger", "target": "fetch"}, {"id": "e2", "source": "fetch", "target": "push"},
                                        {"id": "e3", "source": "push", "target": "notify"}]},
                          manual_minutes_per_run=20, webhook_secret=secrets.token_urlsafe(32),
                          created_by=persona_id(o["id"], "builder"), created_at=ANCHOR - timedelta(days=30))
        s.add(legacy)
        s.flush()
        # Archived history (> 14 days old): run summaries only, step logs are not retained.
        for wf, t in wfs:
            for day in range(15, 57):
                for _ in range(rng.randint(0, max(1, int(3 * o["volume"])))):
                    ok = rng.random() < 0.93 + 0.004 * (57 - day) / 4
                    started = ANCHOR - timedelta(days=day, hours=rng.uniform(0, 10))
                    s.add(WorkflowRun(org_id=o["id"], workflow_id=wf.id, workflow_version=1, definition=wf.definition,
                                      status="succeeded" if ok else "failed", trigger=rng.choice(["webhook", "webhook", "manual", "schedule"]),
                                      input={}, steps_retained=False, cost_usd=round(rng.uniform(0.003, 0.02), 4),
                                      error=None if ok else "HTTP 503 from upstream (archived)",
                                      created_at=started, started_at=started,
                                      finished_at=started + timedelta(seconds=rng.uniform(2, 40))))
            for i in range(rng.randint(3, 6)):  # decided approvals history for the SLA chart
                created = ANCHOR - timedelta(days=rng.randint(15, 56), hours=rng.uniform(0, 8))
                if any(n["type"] == "approval" for n in wf.definition["nodes"]):
                    hist = WorkflowRun(org_id=o["id"], workflow_id=wf.id, workflow_version=1, definition=wf.definition,
                                       status="succeeded", trigger="webhook", input={}, steps_retained=False,
                                       created_at=created, started_at=created, finished_at=created + timedelta(hours=5))
                    s.add(hist)
                    s.flush()
                    node = next(n for n in wf.definition["nodes"] if n["type"] == "approval")
                    hours = rng.uniform(0.5, 14)
                    s.add(ApprovalTask(org_id=o["id"], run_id=hist.id, workflow_id=wf.id, node_id=node["id"],
                                       title=node["label"], payload={}, status="approved" if rng.random() < 0.85 else "rejected",
                                       due_at=created + timedelta(hours=8), decided_by=persona_id(o["id"], "approver"),
                                       created_at=created, decided_at=created + timedelta(hours=hours)))
        s.commit()
        # Recent runs: really executed by the engine (deterministic mock AI + HTTP simulator), then back-dated.
        for wf, t in wfs:
            for k in range(3):
                run, _ = engine.create_run(s, wf, "seed", t["sample_input"], None, idempotency_key=f"seed-{k}")
                engine.execute_run(s, run.id, fast)
                when = ANCHOR - timedelta(days=k * 3 + 1, hours=rng.uniform(0, 6))
                run.created_at = run.started_at = when
                run.finished_at = when + timedelta(seconds=rng.uniform(1, 8)) if run.finished_at else None
                if run.status == "waiting_approval" and k > 0:
                    task = s.scalar(select(ApprovalTask).where(ApprovalTask.run_id == run.id))
                    task.status, task.decided_by = ("approved" if k == 1 else "rejected"), persona_id(o["id"], "approver")
                    task.comment = "Looks good" if k == 1 else "Missing PO reference"
                    task.created_at, task.decided_at = when, when + timedelta(hours=2 + k)
                    task.due_at = when + timedelta(hours=8)
                    s.commit()
                    engine.execute_run(s, run.id, fast)
                    run.finished_at = when + timedelta(hours=2 + k, seconds=3)
                s.commit()
        run, _ = engine.create_run(s, legacy, "seed", {"batch": "2026-12-06"}, None, idempotency_key="seed-legacy")
        engine.execute_run(s, run.id, fast)
        run.created_at = run.started_at = ANCHOR - timedelta(hours=20)
        run.finished_at = ANCHOR - timedelta(hours=20) + timedelta(seconds=9)
        # Event log for process discovery
        name, _ = PROCESS[o["id"]]
        events = _event_log(o["id"], rng)
        ds = ProcessDataset(org_id=o["id"], name=name, source="seed", event_count=len(events),
                            case_count=len({e["case_id"] for e in events}), created_by=persona_id(o["id"], "builder"))
        s.add(ds)
        s.flush()
        s.bulk_insert_mappings(ProcessEvent, [{**e, "dataset_id": ds.id} for e in events])
        s.commit()
    return True
