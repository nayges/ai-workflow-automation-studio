import hashlib
import hmac
import json
import time
from datetime import timedelta

import httpx
from sqlalchemy import inspect, select

from app import cli, db
from app.config import Settings, get_settings
from app.models import User, Workflow, WorkflowRun
from app.services import engine, n8n, worker
from app.services.discovery import analyze, draft_from_variant
from app.services.templates import TEMPLATES

from .conftest import login, wait_run, wf_id

B = "harborline-builder"


def simple(url="https://erp.example/api/x", retries=0, error_branch=False, extra=None):
    nodes = [{"id": "t", "type": "trigger", "label": "Start", "position": {"x": 0, "y": 0}, "config": {"kind": "manual"}},
             {"id": "h", "type": "http", "label": "Call", "position": {"x": 200, "y": 0},
              "config": {"method": "POST", "url": url, "retries": retries, "body": {"n": "{{ trigger.n }}"}}},
             {"id": "n", "type": "notify", "label": "Done", "position": {"x": 400, "y": 0},
              "config": {"channel": "slack", "to": "#ops", "message": "done {{ steps.h.body.id }}"}}]
    edges = [{"id": "1", "source": "t", "target": "h"}, {"id": "2", "source": "h", "target": "n"}]
    if error_branch:
        nodes.append({"id": "f", "type": "notify", "label": "Fallback", "position": {"x": 400, "y": 150},
                      "config": {"channel": "email", "to": "ops@x.example", "message": "failed"}})
        edges.append({"id": "3", "source": "h", "target": "f", "handle": "error"})
    return {"nodes": nodes + (extra or []), "edges": edges}


def create(client, h, name, defn):
    r = client.post("/api/workflows", headers=h, json={"name": name, "definition": defn})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def run(client, h, wid, payload=None, key=None):
    hdr = {**h, **({"Idempotency-Key": key} if key else {})}
    r = client.post(f"/api/workflows/{wid}/run", headers=hdr, json={"input": payload or {}})
    assert r.status_code == 202, r.text
    return r.json()


def test_health_meta_and_demo_personas(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    m = client.get("/api/meta").json()
    assert m["mode"] == "demo" and len(m["organizations"]) == 3
    assert [p["role"] for p in m["organizations"][0]["personas"]] == ["admin", "builder", "approver", "viewer"]
    r = client.get("/api/auth/me", headers=login(client, B))
    assert r.json()["org_name"] == "Harborline Logistics"


def test_auth_errors(client):
    assert client.get("/api/workflows").status_code == 401
    assert client.get("/api/workflows", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert client.post("/api/auth/demo-login", json={"user_id": "nobody"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "x@y.example", "password": "nope"}).status_code == 401


def test_roles_are_enforced(client):
    v, a = login(client, "harborline-viewer"), login(client, "harborline-approver")
    wid = wf_id(client, v, "Invoice intake")
    assert client.post(f"/api/workflows/{wid}/run", headers=v, json={}).status_code == 403
    assert client.patch(f"/api/workflows/{wid}", headers=a, json={"name": "x y"}).status_code == 403
    assert client.get("/api/audit", headers=login(client, B)).status_code == 403
    assert client.get("/api/audit", headers=login(client, "harborline-admin")).status_code == 200
    assert client.get(f"/api/workflows/{wid}/webhook", headers=v).status_code == 403


def test_org_isolation(client):
    h, other = login(client, B), login(client, "veridian-builder")
    wid = wf_id(client, h, "Invoice intake")
    assert client.get(f"/api/workflows/{wid}", headers=other).status_code == 404
    rid = client.get("/api/runs", headers=h).json()[0]["id"]
    assert client.get(f"/api/runs/{rid}", headers=other).status_code == 404
    assert client.post(f"/api/runs/{rid}/replay", headers=other).status_code == 404
    names = {w["name"] for w in client.get("/api/workflows", headers=other).json()}
    assert "Employee onboarding" not in names
    task = client.get("/api/approvals", headers=h).json()[0]
    assert client.post(f"/api/approvals/{task['id']}/decide", headers=login(client, "veridian-approver"),
                       json={"decision": "approved"}).status_code == 404
    dl = client.get("/api/dead-letters", headers=h).json()[0]
    assert client.post(f"/api/dead-letters/{dl['id']}/resolve", headers=other, json={}).status_code == 404
    ds = client.get("/api/discovery/datasets", headers=h).json()[0]
    assert client.get(f"/api/discovery/datasets/{ds['id']}/analysis", headers=other).status_code == 404


def test_validation_rules():
    assert engine.validate(simple()) == []
    assert "definition must be an object" in engine.validate([])
    assert engine.validate({"nodes": 1}) == ["definition needs 'nodes' and 'edges' lists"]
    bad = simple()
    bad["edges"].append({"id": "loop", "source": "n", "target": "h"})
    assert any("cycle" in i for i in engine.validate(bad))
    two = simple(extra=[{"id": "t2", "type": "trigger", "config": {}}])
    assert "a workflow needs exactly one trigger node" in engine.validate(two)
    odd = {"nodes": [{"id": "t", "type": "trigger", "config": {"kind": "schedule"}}, {"id": "x", "type": "wat"},
                     {"id": "h", "type": "http", "config": {"url": "ftp://x", "method": "TRACE", "retries": 9}},
                     {"id": "a", "type": "ai", "config": {"task": "dance"}}, {"id": "c", "type": "condition", "config": {"expression": "1 +"}},
                     {"id": "m", "type": "transform", "config": {"mapping": {"k": "__x.__y"}}}, {"id": "m2", "type": "transform", "config": {}},
                     {"id": "nn", "type": "notify", "config": {"channel": "fax"}}, {"id": "t", "type": "delay"}, {"type": "x"},
                     {"id": "cfg", "type": "delay", "config": []}],
           "edges": [{"id": "e", "source": "t", "target": "zzz"}, {"id": "e2", "source": "h", "target": "t"},
                     {"id": "e3", "source": "a", "target": "c", "handle": "approved"}, "x"]}
    issues = " | ".join(engine.validate(odd))
    for frag in ("schedule needs", "unknown node type", "http(s) URL", "unsupported HTTP method", "AI task", "syntax error",
                 "private names", "non-empty mapping", "notify channel", "retries must be", "duplicate node id",
                 "string id", "unknown node", "has no 'approved' output", "edges must be objects"):
        assert frag in issues, frag
    assert any("cannot have incoming" in i for i in engine.validate({"nodes": [{"id": "t", "type": "trigger"}, {"id": "d", "type": "delay"}], "edges": [{"source": "d", "target": "t"}]}))
    unreachable = simple(extra=[{"id": "lonely", "type": "delay", "config": {}}])
    assert any("unreachable" in i for i in engine.validate(unreachable))
    assert len(engine.validate({"nodes": [{"id": str(i), "type": "delay"} for i in range(61)], "edges": []})) >= 1


def test_workflow_crud_versioning_and_activation(client):
    h = login(client, B)
    wid = create(client, h, "My flow", simple())
    assert client.post("/api/workflows", headers=h, json={"name": "My flow"}).status_code == 409
    r = client.post("/api/workflows", headers=h, json={"name": "Broken", "definition": {"nodes": [], "edges": []}})
    assert r.status_code == 422 and r.json()["issues"]
    blank = client.post("/api/workflows", headers=h, json={"name": "Blank one"}).json()
    assert blank["node_count"] == 1
    d = simple()
    d["nodes"][1]["label"] = "Renamed"
    w = client.patch(f"/api/workflows/{wid}", headers=h, json={"definition": d, "status": "active", "description": "x"}).json()
    assert w["version"] == 2 and w["status"] == "active" and w["issues"] == []
    bad = simple()
    bad["edges"] = []
    client.patch(f"/api/workflows/{wid}", headers=h, json={"definition": bad, "status": "draft"})
    assert client.patch(f"/api/workflows/{wid}", headers=h, json={"status": "active"}).status_code == 422
    assert client.post("/api/workflows/validate", headers=h, json={"definition": bad}).json()["valid"] is False
    assert client.get("/api/workflows/9999", headers=h).status_code == 404
    lst = client.get("/api/workflows", headers=h).json()
    assert any(x["name"] == "Invoice intake" and x["runs"] > 0 and x["success_rate"] is not None for x in lst)


def test_templates_gallery_and_use(client):
    h = login(client, B)
    t = client.get("/api/templates", headers=h).json()
    assert {x["key"] for x in t} >= {"invoice-intake", "lead-routing", "support-triage", "employee-onboarding",
                                       "contract-review", "weekly-report"}
    assert all(engine.validate(x["definition"]) == [] for x in TEMPLATES)
    r = client.post("/api/templates/invoice-intake/use", headers=h)
    assert r.status_code == 201 and r.json()["name"] == "Invoice intake (2)"
    assert client.post("/api/templates/nope/use", headers=h).status_code == 404


def test_export_import_and_n8n(client):
    h = login(client, B)
    wid = wf_id(client, h, "Invoice intake")
    doc = client.get(f"/api/workflows/{wid}/export", headers=h).json()
    assert doc["format"] == "wfstudio/v1"
    r = client.post("/api/workflows/import", headers=h, json={"document": doc})
    assert r.status_code == 201 and r.json()["name"] == "Invoice intake (imported)"
    assert client.post("/api/workflows/import", headers=h, json={"document": {"format": "other"}}).status_code == 422
    bad = json.loads(json.dumps(doc))
    bad["workflow"]["definition"]["edges"] = []
    assert client.post("/api/workflows/import", headers=h, json={"document": bad, "name": "x y"}).status_code == 422
    n = client.get(f"/api/workflows/{wid}/export/n8n", headers=h).json()
    types = {x["type"] for x in n["nodes"]}
    assert {"n8n-nodes-base.webhook", "n8n-nodes-base.if", "n8n-nodes-base.httpRequest", "n8n-nodes-base.slack",
            "n8n-nodes-base.emailSend", "n8n-nodes-base.noOp"} <= types
    assert {u["type"] for u in n["unsupported"]} == {"ai", "approval"}
    assert len(n["connections"]["Amount over $2,500?"]["main"]) == 2


def test_n8n_maps_every_simple_type():
    defn = {"nodes": [
        {"id": "t", "type": "trigger", "label": "S", "config": {"kind": "schedule", "interval_minutes": 5}},
        {"id": "d", "type": "delay", "label": "D", "config": {"seconds": 3}},
        {"id": "m", "type": "transform", "label": "D", "config": {"mapping": {"a": "1"}}}],
        "edges": [{"source": "t", "target": "d"}, {"source": "d", "target": "m"}, {"source": "d", "target": "m", "handle": "error"}]}
    out = n8n.export_n8n("x", defn)
    assert [x["type"] for x in out["nodes"]] == ["n8n-nodes-base.scheduleTrigger", "n8n-nodes-base.wait", "n8n-nodes-base.set"]
    assert out["nodes"][2]["name"] == "D " and not out["unsupported"]
    assert n8n.export_n8n("m", {"nodes": [{"id": "t", "type": "trigger", "config": {}}], "edges": []})["nodes"][0]["type"] == "n8n-nodes-base.manualTrigger"


def test_manual_run_timeline_masking_and_idempotency(client, session):
    h = login(client, B)
    wid = wf_id(client, h, "Invoice intake")
    payload = {"text": "Invoice INV-9 total $120.00 from billing@vendor.example", "vendor": "V"}
    first = run(client, h, wid, payload, key="order-1")
    again = run(client, h, wid, payload, key="order-1")
    assert again["deduplicated"] and again["run_id"] == first["run_id"]
    r = wait_run(client, h, first["run_id"])
    assert r["status"] == "succeeded"
    steps = {s["node_id"]: s for s in r["steps"]}
    assert steps["approve"]["status"] == "skipped" and steps["post"]["status"] == "succeeded"
    assert steps["extract"]["output"]["amount"] == 120.0 and steps["extract"]["output"]["provider"] == "mock"
    assert "billing@vendor.example" not in json.dumps(r) and "b***@vendor.example" in json.dumps(r)
    assert r["cost_usd"] > 0
    notes = client.get("/api/notifications", headers=h).json()
    assert notes[0]["delivered"] is False
    assert client.get("/api/runs?status=succeeded&workflow_id=%d" % wid, headers=h).json()


def test_retries_with_backoff_then_success(client):
    h = login(client, B)
    wid = create(client, h, "Flaky", simple(url="https://api.example/flaky", retries=3))
    r = wait_run(client, h, run(client, h, wid, {"n": 1})["run_id"])
    step = next(s for s in r["steps"] if s["node_id"] == "h")
    assert r["status"] == "succeeded" and step["attempts"] == 3
    assert any("exponential backoff" in log["msg"] for log in step["logs"])


def test_error_branch_handles_failure(client):
    h = login(client, B)
    wid = create(client, h, "With fallback", simple(url="https://api.example/down", retries=1, error_branch=True))
    r = wait_run(client, h, run(client, h, wid)["run_id"])
    st = {s["node_id"]: s["status"] for s in r["steps"]}
    assert r["status"] == "succeeded" and st == {"t": "succeeded", "h": "handled", "n": "skipped", "f": "succeeded"}


def test_failure_dead_letter_replay_from_failed_step(client):
    h = login(client, B)
    wid = create(client, h, "Will fail", simple(url="https://api.example/down", retries=2))
    rid = run(client, h, wid, {"n": 5})["run_id"]
    r = wait_run(client, h, rid)
    assert r["status"] == "failed" and r["failed_node"] == "h" and r["can_replay"]
    dl = [d for d in client.get("/api/dead-letters", headers=h).json() if d["run_id"] == rid][0]
    assert dl["attempts"] == 3
    assert client.post(f"/api/runs/{r['steps'][0] and rid}/replay", headers=login(client, "harborline-viewer")).status_code == 403
    client.patch(f"/api/workflows/{wid}", headers=h, json={"definition": simple(url="https://api.example/fixed")})
    rep = client.post(f"/api/runs/{rid}/replay", headers=h).json()
    assert rep["from_node"] == "h"
    r2 = wait_run(client, h, rep["run_id"])
    st = {s["node_id"]: s["status"] for s in r2["steps"]}
    assert r2["status"] == "succeeded" and r2["replay_of"] == rid and st["t"] == "reused" and st["h"] == "succeeded"
    assert client.post(f"/api/runs/{rep['run_id']}/replay", headers=h).status_code == 409
    replayed = client.get("/api/dead-letters?status=replayed", headers=h).json()
    assert any(d["id"] == dl["id"] for d in replayed)
    open_dl = client.get("/api/dead-letters", headers=h).json()[0]
    assert client.post(f"/api/dead-letters/{open_dl['id']}/resolve", headers=h, json={"note": "vendor fixed"}).json()["status"] == "resolved"
    assert client.post(f"/api/dead-letters/{open_dl['id']}/resolve", headers=h, json={}).status_code == 409
    archived = client.get("/api/runs?limit=200", headers=h).json()
    old = next(x for x in archived if not x["steps_retained"])
    assert client.post(f"/api/runs/{old['id']}/replay", headers=h).status_code == 409


def test_human_approval_pauses_and_resumes(client):
    h, ap = login(client, B), login(client, "harborline-approver")
    wid = wf_id(client, h, "Invoice intake")
    rid = run(client, h, wid, {"text": "Invoice INV-500 total $9,900.00 due 2026-12-31 from ap@big.example"})["run_id"]
    r = wait_run(client, h, rid)
    assert r["status"] == "waiting_approval", [(s["node_id"], s["status"], s["output"]) for s in r["steps"] if s["node_id"] in ("extract", "check")]
    task = next(t for t in client.get("/api/approvals", headers=ap).json() if t["run_id"] == rid)
    assert task["payload"]["extract"]["amount"] == 9900.0 and "ap@big" not in json.dumps(task)
    assert client.post(f"/api/approvals/{task['id']}/decide", headers=h, json={"decision": "approved"}).status_code == 403
    d = client.post(f"/api/approvals/{task['id']}/decide", headers=ap, json={"decision": "approved", "comment": "ok"})
    assert d.json()["status"] == "approved"
    assert client.post(f"/api/approvals/{task['id']}/decide", headers=ap, json={"decision": "rejected"}).status_code == 409
    r = wait_run(client, h, rid, until=("succeeded", "failed"))
    st = {s["node_id"]: s["status"] for s in r["steps"]}
    assert r["status"] == "succeeded" and st["approve"] == "succeeded" and st["post"] == "succeeded" and st["rejected"] == "skipped"
    assert client.get("/api/approvals?status=all", headers=ap).json()
    assert client.post("/api/approvals/99999/decide", headers=ap, json={"decision": "approved"}).status_code == 404


def _sign(secret, ts, body):
    return hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def test_webhook_hmac_verification(client):
    h = login(client, B)
    wid = wf_id(client, h, "Support ticket triage")
    info = client.get(f"/api/workflows/{wid}/webhook", headers=h).json()
    body = json.dumps({"text": "billing question about a refund", "customer": "Acme"}).encode()
    ts = str(int(time.time()))
    good = {"X-Timestamp": ts, "X-Signature": "sha256=" + _sign(info["secret"], ts, body), "Content-Type": "application/json"}
    r = client.post(f"/api/hooks/{wid}", content=body, headers={**good, "Idempotency-Key": "evt-1"})
    assert r.status_code == 202
    assert client.post(f"/api/hooks/{wid}", content=body, headers={**good, "Idempotency-Key": "evt-1"}).json()["deduplicated"]
    assert wait_run(client, h, r.json()["run_id"])["trigger"] == "webhook"
    assert client.post(f"/api/hooks/{wid}", content=body + b" ", headers=good).status_code == 401
    assert client.post(f"/api/hooks/{wid}", content=body, headers={"X-Timestamp": ts}).status_code == 401
    old = str(int(time.time()) - 3600)
    assert client.post(f"/api/hooks/{wid}", content=body, headers={"X-Timestamp": old, "X-Signature": _sign(info["secret"], old, body)}).status_code == 401
    assert client.post("/api/hooks/99999", content=body, headers=good).status_code == 401
    arr = b"[1]"
    assert client.post(f"/api/hooks/{wid}", content=arr, headers={"X-Timestamp": ts, "X-Signature": _sign(info["secret"], ts, arr)}).status_code == 422
    junk = b"{nope"
    assert client.post(f"/api/hooks/{wid}", content=junk, headers={"X-Timestamp": ts, "X-Signature": _sign(info["secret"], ts, junk)}).status_code == 422
    client.post(f"/api/workflows/{wid}/webhook/rotate", headers=h)
    assert client.post(f"/api/hooks/{wid}", content=body, headers=good).status_code == 401
    secret2 = client.get(f"/api/workflows/{wid}/webhook", headers=h).json()["secret"]
    client.patch(f"/api/workflows/{wid}", headers=h, json={"status": "draft"})
    assert client.post(f"/api/hooks/{wid}", content=body, headers={"X-Timestamp": ts, "X-Signature": _sign(secret2, ts, body)}).status_code == 409
    client.patch(f"/api/workflows/{wid}", headers=h, json={"status": "archived"})
    assert client.post(f"/api/workflows/{wid}/run", headers=h, json={}).status_code == 409


def test_all_node_types_and_condition_branches(client):
    h = login(client, B)
    for name, payload, hot in (("Lead routing", {"text": "enterprise demo pricing", "company": "G", "employees": 400}, True),
                               ("Lead routing", {"text": "hello", "company": "S", "employees": 5}, False)):
        wid = client.post("/api/templates/lead-routing/use", headers=h).json()["id"]
        r = wait_run(client, h, run(client, h, wid, payload)["run_id"])
        st = {s["node_id"]: s["status"] for s in r["steps"]}
        assert r["status"] == "succeeded" and (st["crm"] == "succeeded") == hot and (st["nurture"] == "succeeded") != hot
    wid = client.post("/api/templates/employee-onboarding/use", headers=h).json()["id"]
    rid = run(client, h, wid, {"name": "Jo", "email": "jo@x.example", "department": "it", "start_date": "2027-01-04"})["run_id"]
    assert wait_run(client, h, rid)["status"] == "waiting_approval"


def test_engine_edge_cases_direct(client, session):
    s = session
    wf = s.scalar(select(Workflow).where(Workflow.org_id == "harborline", Workflow.name == "Weekly report"))
    fast = Settings(retry_backoff_scale=0, delay_scale=0, http_allowlist="real.test")
    defn = {"nodes": [
        {"id": "t", "type": "trigger", "config": {"kind": "manual"}},
        {"id": "a", "type": "ai", "config": {"task": "summarize", "input": "{{ trigger.missing }}"}},
        {"id": "x", "type": "transform", "config": {"mapping": {"v": "trigger.a + 'x'"}}},
        {"id": "c", "type": "condition", "config": {"expression": "trigger.a < 'x'"}},
        {"id": "n", "type": "notify", "config": {"channel": "email", "fail": True}},
        {"id": "r", "type": "http", "config": {"url": "https://real.test/ok", "method": "GET"}},
        {"id": "z", "type": "http", "config": {"url": "https://evil.test/", "method": "GET"}},
        {"id": "d", "type": "delay", "config": {"seconds": 5}}],
        "edges": [{"source": "t", "target": k, "handle": "out"} for k in ("a", "x", "c", "n", "r", "z", "d")]
        + [{"source": k, "target": "d", "handle": "error"} for k in ("a", "x", "c", "n", "z")]}
    assert engine.validate(defn) == []
    wf.definition = defn
    s.commit()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text="plain"))
    run_, _ = engine.create_run(s, wf, "manual", {"a": 1}, None)
    out = engine.execute_run(s, run_.id, fast, transport)
    st = {x.node_id: x for x in s.scalars(select(engine.StepRun).where(engine.StepRun.run_id == out.id))}
    assert out.status == "succeeded"
    assert {k: st[k].status for k in ("a", "x", "c", "n", "z")} == dict.fromkeys(("a", "x", "c", "n", "z"), "handled")
    assert "not in HTTP_ALLOWLIST" in st["z"].error and st["r"].output["body"] == {"text": "plain"}
    assert engine.execute_run(s, out.id, fast).status == "succeeded"  # finished runs are not re-executed
    ok, _ = engine.create_run(s, wf, "manual", {}, None)
    s.get(WorkflowRun, ok.id).status = "succeeded"
    s.commit()
    assert engine.simulate_http("GET", "https://a.example/slow", None, 1, "k")[0] == 504
    wf.definition = {"nodes": [], "edges": []}
    s.commit()
    try:
        engine.create_run(s, wf, "manual", {}, None)
    except engine.AppError as e:
        assert e.status == 422
    try:
        engine.create_replay(s, out, wf, None)
    except engine.AppError as e:
        assert e.status == 409


def test_schedule_tick(client, session):
    s = session
    wf = s.scalar(select(Workflow).where(Workflow.org_id == "veridian", Workflow.name == "Weekly report"))
    assert worker.schedule_tick() == []  # first tick only plans the next run
    s.expire_all()
    wf = s.get(Workflow, wf.id)
    wf.next_scheduled_at = engine.now() - timedelta(minutes=1)
    s.commit()
    created = worker.schedule_tick()
    assert len(created) >= 1
    assert s.get(WorkflowRun, created[0]).trigger == "schedule"


def test_discovery_seeded_analysis_upload_and_draft(client):
    h = login(client, B)
    ds = client.get("/api/discovery/datasets", headers=h).json()[0]
    a = client.get(f"/api/discovery/datasets/{ds['id']}/analysis", headers=h).json()
    assert a["cases"] == 240 and a["variants"][0]["rank"] == 1 and a["variant_count"] > 1
    assert "Approve" in a["bottlenecks"][0]["to"] and a["candidates"][0]["automation_score"] > 0
    assert any(c["rework_cases"] > 0 for c in a["candidates"])
    d = client.post(f"/api/discovery/datasets/{ds['id']}/draft-workflow", headers=h, json={"variant_rank": 1})
    assert d.status_code == 201
    wf = client.get(f"/api/workflows/{d.json()['workflow_id']}", headers=h).json()
    assert wf["status"] == "draft" and wf["issues"] == []
    assert client.post(f"/api/discovery/datasets/{ds['id']}/draft-workflow", headers=h, json={"variant_rank": 1}).status_code == 201
    assert client.post(f"/api/discovery/datasets/{ds['id']}/draft-workflow", headers=h, json={"variant_rank": 10}).status_code == 422
    csv = "case_id,activity,timestamp,resource\n1,Receive email,2026-01-01T09:00:00,a\n1,Enter order,2026-01-01T10:00:00Z,b\n2,Receive email,2026-01-02T09:00:00,a\n2,Enter order,2026-01-02T12:00:00,a\n"
    r = client.post("/api/discovery/datasets", headers=h, json={"name": "Orders", "csv": csv})
    assert r.status_code == 201 and r.json()["cases"] == 2
    assert client.post("/api/discovery/datasets", headers=h, json={"name": "Orders", "csv": csv}).status_code == 409
    for bad in ("x", "a,b\n1,2", "case_id,activity,timestamp\n", "case_id,activity,timestamp\n1,,2026-01-01",
                "case_id,activity,timestamp\n1,A,yesterday", " "):
        assert client.post("/api/discovery/datasets", headers=h, json={"name": "Bad set", "csv": bad}).status_code == 422, bad
    assert client.post("/api/discovery/datasets", headers=login(client, "harborline-viewer"), json={"name": "V set", "csv": csv}).status_code == 403


def test_draft_from_variant_maps_activity_types():
    d = draft_from_variant("x", ["Receive", "Approve invoice", "Send email", "Do something", "Check data"])
    assert [n["type"] for n in d["nodes"]] == ["trigger", "approval", "notify", "transform", "ai"]
    assert d["edges"][1]["handle"] == "approved" and engine.validate(d) == []


def test_dashboard_kpis(client):
    h = login(client, "veridian-viewer")
    d = client.get("/api/dashboard", headers=h).json()
    assert d["runs"] > 50 and 50 < d["success_rate"] <= 100 and d["hours_saved"] > 0
    assert d["cost_per_run_usd"] > 0 and d["approval_sla"]["decided"] > 0 and d["approval_sla"]["within_sla_pct"] is not None
    assert d["weekly"] and d["workflows"][0]["hours_saved"] >= d["workflows"][-1]["hours_saved"]
    assert d["open_dead_letters"] == 1


def test_audit_log_records_actions(client):
    h, adm = login(client, B), login(client, "harborline-admin")
    create(client, h, "Audited", simple())
    actions = {e["action"] for e in client.get("/api/audit", headers=adm).json()}
    assert "workflow.create" in actions


def test_production_mode_and_login(client, monkeypatch, session):
    from app.security import hash_password
    u = session.get(User, "harborline-viewer")
    u.password_hash = hash_password("correct-horse-battery", 1000)
    session.commit()
    assert client.post("/api/auth/login", json={"email": u.email, "password": "correct-horse-battery"}).status_code == 200
    monkeypatch.setenv("APP_MODE", "production")
    get_settings.cache_clear()
    assert client.post("/api/auth/demo-login", json={"user_id": B}).status_code == 404
    assert client.post("/api/auth/login", json={"email": u.email, "password": "correct-horse-battery"}).status_code == 503
    assert client.get("/api/workflows", headers={"Authorization": "Bearer x"}).status_code == 503
    assert client.get("/api/meta").json()["organizations"] == []
    get_settings.cache_clear()


def test_middlewares(client):
    r = client.post("/api/workflows/import", headers={"Content-Length": "999999999"}, content=b"{}")
    assert r.status_code == 413
    assert client.get("/api/health").headers["X-Frame-Options"] == "DENY"
    bad = client.post("/api/workflows", headers=login(client, B), json={"name": "x"})
    assert bad.status_code == 422 and bad.json()["errors"]


def test_rate_limit(monkeypatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT_PER_MINUTE", "2")
    get_settings.cache_clear()
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app()) as c:
        codes = [c.post("/api/auth/demo-login", json={"user_id": "nobody"}).status_code for _ in range(3)]
    assert codes[-1] == 429
    get_settings.cache_clear()


def test_migrations_and_cli(client, session, capsys, monkeypatch):
    assert {"workflows", "workflow_runs", "step_runs", "approval_tasks", "dead_letters", "process_events", "audit_events"} <= set(inspect(db.get_engine()).get_table_names())
    assert cli.main(["seed"]) == 0 and '"created": false' in capsys.readouterr().out
    monkeypatch.setenv("WFSTUDIO_NEW_PASSWORD", "short")
    args = ["create-user", "--id", "u-new", "--org", "harborline", "--email", "new@harborline.example", "--name", "New", "--role", "builder"]
    assert cli.main(args) == 1
    monkeypatch.setenv("WFSTUDIO_NEW_PASSWORD", "a-very-long-password")
    assert cli.main([*args[:4], "nope", *args[5:]]) == 1
    assert cli.main(args) == 0
    assert cli.main(["reset-demo", "--confirm-database", "wrong"]) == 1
    assert cli.main(["reset-demo", "--confirm-database", db.get_engine().url.database]) == 0
    assert cli.main(["migrate"]) == 0
