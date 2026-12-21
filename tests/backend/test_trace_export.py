"""Agent execution trace & tool-call audit export (JSON / CSV), filters, masking and org isolation."""
import csv
import io
import json

from .conftest import login, wait_run, wf_id

B = "harborline-builder"


def _csv_rows(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))


def test_export_json_has_traces_ai_steps_and_summary(client):
    h = login(client, B)
    r = client.get("/api/runs/export", headers=h)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="agent-execution-traces.json"'
    doc = json.loads(r.text)
    assert doc["organization"] and doc["runs"]
    s = doc["summary"]
    assert s["runs"] == len(doc["runs"]) and s["steps"] == sum(len(x["trace"]) for x in doc["runs"])
    assert s["ai_steps"] > 0 and "ai" in s["steps_by_type"]
    ai = [t for x in doc["runs"] for t in x["trace"] if t["node_type"] == "ai"]
    assert all(t["ai"] is not None and t["ai"]["provider"] for t in ai if t["status"] == "succeeded")
    assert all(t["ai"] is None for x in doc["runs"] for t in x["trace"] if t["node_type"] != "ai")
    seqs = [t["seq"] for t in doc["runs"][0]["trace"]]
    assert seqs == sorted(seqs)


def test_export_includes_human_approval_decisions(client):
    h, ap = login(client, B), login(client, "harborline-approver")
    wid = wf_id(client, h, "Invoice intake")
    rid = client.post(f"/api/workflows/{wid}/run", headers=h,
                      json={"input": {"text": "Invoice INV-501 total $9,900.00 due 2026-12-31 from ap@big.example"}}).json()["run_id"]
    assert wait_run(client, h, rid)["status"] == "waiting_approval"
    task = next(t for t in client.get("/api/approvals", headers=ap).json() if t["run_id"] == rid)
    client.post(f"/api/approvals/{task['id']}/decide", headers=ap, json={"decision": "approved", "comment": "ok"})
    wait_run(client, h, rid, until=("succeeded", "failed"))
    doc = client.get(f"/api/runs/{rid}/trace", headers=h).json()
    run = doc["runs"][0]
    assert run["run_id"] == rid and run["metrics"]["human_in_the_loop"] is True
    approvals = [t["approval"] for t in run["trace"] if t["approval"]]
    assert len(approvals) == 1 and approvals[0]["status"] == "approved" and approvals[0]["decided_by"]
    assert run["status"] == "succeeded" and run["metrics"]["hours_saved"] > 0


def test_export_csv_one_row_per_step_and_masked(client):
    h = login(client, B)
    r = client.get("/api/runs/export?format=csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="agent-execution-traces.csv"'
    rows = _csv_rows(r.text)
    doc = client.get("/api/runs/export", headers=h).json()
    expected = sum(max(1, len(x["trace"])) for x in doc["runs"])
    assert len(rows) == expected
    assert list(rows[0].keys())[0] == "run_id" and "approval_status" in rows[0]
    assert "ap@big.example" not in r.text


def test_export_filters_by_status_and_workflow(client):
    h = login(client, B)
    failed = client.get("/api/runs/export?status=failed", headers=h).json()
    assert failed["runs"] and all(x["status"] == "failed" for x in failed["runs"])
    assert failed["filters"]["status"] == "failed"
    wid = wf_id(client, h, "Invoice intake")
    one = client.get(f"/api/runs/export?workflow_id={wid}", headers=h).json()
    assert one["runs"] and all(x["workflow_id"] == wid for x in one["runs"])
    limited = client.get("/api/runs/export?limit=3", headers=h).json()
    assert len(limited["runs"]) == 3
    assert client.get("/api/runs/export?format=xml", headers=h).status_code == 422
    assert client.get("/api/runs/export?limit=0", headers=h).status_code == 422


def test_single_run_trace_csv_and_isolation(client):
    h, other = login(client, B), login(client, "veridian-builder")
    rid = client.get("/api/runs", headers=h).json()[0]["id"]
    r = client.get(f"/api/runs/{rid}/trace?format=csv", headers=h)
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="run-{rid}-trace.csv"'
    assert {row["run_id"] for row in _csv_rows(r.text)} == {str(rid)}
    assert client.get(f"/api/runs/{rid}/trace", headers=other).status_code == 404
    assert client.get("/api/runs/export").status_code == 401
    mine = {x["run_id"] for x in client.get("/api/runs/export?limit=1000", headers=h).json()["runs"]}
    theirs = {x["run_id"] for x in client.get("/api/runs/export?limit=1000", headers=other).json()["runs"]}
    assert mine and theirs and not (mine & theirs)
    assert client.get(f"/api/runs/{rid}", headers=h).status_code == 200  # existing detail route still works


def test_csv_formula_guard_and_empty_trace():
    from app.services.trace_export import _cell, export_csv

    assert _cell("=SUM(A1)") == "'=SUM(A1)" and _cell(None) == "" and _cell(True) == "true"
    out = export_csv([{"run_id": 1, "workflow_id": 2, "workflow_name": "w", "status": "failed", "trigger": "manual",
                       "trace": []}])
    assert len(_csv_rows(out)) == 1
