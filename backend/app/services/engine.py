"""Workflow definition validation and the DAG execution engine.

A run walks the nodes in topological order. A node executes only when at least one incoming edge is *active*;
otherwise it is skipped. Each executed node emits the handles it activates: "out" for ordinary steps, "true"/"false"
for conditions, "approved"/"rejected" for approvals and "error" when a step fails after its retries and an error
branch exists. A failure with no error branch fails the run and writes a dead-letter entry.

Execution is resumable: steps that already finished (succeeded / handled / skipped / reused) are not executed again,
which is how a run continues after a human approval and how a replay starts from the failed step.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import ApprovalTask, DeadLetter, Notification, Organization, StepRun, Workflow, WorkflowRun
from . import ai, expr
from .errors import AppError
from .pii import mask

log = logging.getLogger("wfstudio.engine")
NODE_TYPES = ("trigger", "http", "ai", "condition", "transform", "approval", "delay", "notify")
HANDLES = {"trigger": {"out"}, "http": {"out", "error"}, "ai": {"out", "error"}, "transform": {"out", "error"},
           "condition": {"true", "false", "error"}, "approval": {"approved", "rejected"}, "delay": {"out"},
           "notify": {"out", "error"}}
DONE = {"succeeded", "handled", "skipped", "reused"}
MAX_NODES = 60


class StepFailure(Exception):
    pass


class WaitForApproval(Exception):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- validation
def validate(defn: dict) -> list[str]:
    """Return a list of human-readable problems (empty list = valid)."""
    issues: list[str] = []
    if not isinstance(defn, dict):
        return ["definition must be an object"]
    nodes, edges = defn.get("nodes"), defn.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return ["definition needs 'nodes' and 'edges' lists"]
    if len(nodes) > MAX_NODES:
        issues.append(f"too many nodes (max {MAX_NODES})")
    ids: dict[str, dict] = {}
    for n in nodes:
        if not isinstance(n, dict) or not isinstance(n.get("id"), str) or not n["id"]:
            issues.append("every node needs a string id")
            continue
        if n["id"] in ids:
            issues.append(f"duplicate node id {n['id']}")
        ids[n["id"]] = n
        t, cfg = n.get("type"), n.get("config") or {}
        if t not in NODE_TYPES:
            issues.append(f"{n['id']}: unknown node type {t!r}")
            continue
        if not isinstance(cfg, dict):
            issues.append(f"{n['id']}: config must be an object")
            continue
        if t == "trigger" and cfg.get("kind", "manual") not in ("manual", "webhook", "schedule"):
            issues.append(f"{n['id']}: trigger kind must be manual, webhook or schedule")
        if t == "trigger" and cfg.get("kind") == "schedule" and not (1 <= int(cfg.get("interval_minutes") or 0) <= 10080):
            issues.append(f"{n['id']}: schedule needs interval_minutes between 1 and 10080")
        if t == "http":
            u = urlparse(str(cfg.get("url", "")))
            if u.scheme not in ("http", "https") or not u.hostname:
                issues.append(f"{n['id']}: HTTP step needs an http(s) URL")
            if cfg.get("method", "GET") not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                issues.append(f"{n['id']}: unsupported HTTP method")
        if t == "ai" and cfg.get("task") not in ("classify", "extract", "summarize", "draft"):
            issues.append(f"{n['id']}: AI task must be classify, extract, summarize or draft")
        if t in ("condition",):
            try:
                expr.compile_check(cfg.get("expression", ""))
            except expr.ExprError as e:
                issues.append(f"{n['id']}: {e}")
        if t == "transform":
            mapping = cfg.get("mapping")
            if not isinstance(mapping, dict) or not mapping:
                issues.append(f"{n['id']}: transform needs a non-empty mapping")
            else:
                for k, v in mapping.items():
                    try:
                        expr.compile_check(v)
                    except expr.ExprError as e:
                        issues.append(f"{n['id']}.{k}: {e}")
        if t == "notify" and cfg.get("channel") not in ("email", "slack"):
            issues.append(f"{n['id']}: notify channel must be email or slack")
        if t in ("http", "ai", "transform", "notify") and not 0 <= int(cfg.get("retries", 0) or 0) <= 5:
            issues.append(f"{n['id']}: retries must be 0-5")
    triggers = [n for n in ids.values() if n.get("type") == "trigger"]
    if len(triggers) != 1:
        issues.append("a workflow needs exactly one trigger node")
    adj: dict[str, list[str]] = {i: [] for i in ids}
    indeg = {i: 0 for i in ids}
    for e in edges:
        if not isinstance(e, dict):
            issues.append("edges must be objects")
            continue
        s, t = e.get("source"), e.get("target")
        if s not in ids or t not in ids:
            issues.append(f"edge {e.get('id', '?')} references an unknown node")
            continue
        h = e.get("handle") or "out"
        if h not in HANDLES.get(ids[s].get("type"), set()):
            issues.append(f"edge {e.get('id', '?')}: {ids[s].get('type')} node has no '{h}' output")
        if ids[t].get("type") == "trigger":
            issues.append("a trigger cannot have incoming edges")
        adj[s].append(t)
        indeg[t] += 1
    if not issues and len(topo_order(defn)) != len(ids):
        issues.append("workflow contains a cycle (it must be a DAG)")
    if not issues:
        reach, stack = set(), [triggers[0]["id"]]
        while stack:
            x = stack.pop()
            if x not in reach:
                reach.add(x)
                stack.extend(adj[x])
        unreachable = sorted(set(ids) - reach)
        if unreachable:
            issues.append(f"unreachable from the trigger: {', '.join(unreachable)}")
    return issues


def topo_order(defn: dict) -> list[str]:
    ids = [n["id"] for n in defn["nodes"]]
    indeg = {i: 0 for i in ids}
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for e in defn["edges"]:
        if e.get("source") in adj and e.get("target") in indeg:
            adj[e["source"]].append(e["target"])
            indeg[e["target"]] += 1
    ready = [i for i in ids if indeg[i] == 0]
    out = []
    while ready:
        x = ready.pop(0)
        out.append(x)
        for y in adj[x]:
            indeg[y] -= 1
            if indeg[y] == 0:
                ready.append(y)
    return out


# ---------------------------------------------------------------- HTTP (simulator + allow-listed real calls)
def simulate_http(method: str, url: str, body, attempt: int, idem_key: str) -> tuple[int, dict]:
    """Deterministic stand-in for external systems on *.example hosts (RFC 2606 reserved, never resolvable)."""
    path = urlparse(url).path
    if "/down" in path:
        return 500, {"error": "simulated outage"}
    if "/flaky" in path and attempt < 3:
        return 503, {"error": "simulated transient failure", "attempt": attempt}
    if "/slow" in path:
        return 504, {"error": "simulated gateway timeout"}
    rid = hashlib.sha256(f"{method}{url}{idem_key}".encode()).hexdigest()[:10]
    return 200, {"ok": True, "id": f"rec_{rid}", "method": method, "path": path, "received": body,
                 "idempotency_key": idem_key}


def do_http(cfg: dict, ctx: dict, settings: Settings, attempt: int, idem_key: str,
            transport: httpx.BaseTransport | None) -> dict:
    method = cfg.get("method", "GET")
    url = expr.render(str(cfg.get("url", "")), ctx)
    body = None
    if cfg.get("body"):
        rendered = expr.render(json.dumps(cfg["body"]), ctx) if isinstance(cfg["body"], (dict, list)) else expr.render(str(cfg["body"]), ctx)
        try:
            body = json.loads(rendered)
        except ValueError:
            body = rendered
    host = (urlparse(url).hostname or "").lower()
    if host.endswith(".example"):
        status, data = simulate_http(method, url, body, attempt, idem_key)
    elif host in settings.http_allowlist_hosts:
        with httpx.Client(timeout=settings.http_timeout_s, transport=transport, follow_redirects=False) as c:
            r = c.request(method, url, json=body if body is not None else None, headers={"Idempotency-Key": idem_key})
            status = r.status_code
            try:
                data = r.json()
            except ValueError:
                data = {"text": r.text[:2000]}
    else:
        raise StepFailure(f"host '{host}' is not in HTTP_ALLOWLIST (only *.example simulator hosts are allowed by default)")
    if status >= 400:
        raise StepFailure(f"HTTP {status} from {host}")
    return {"status": status, "body": data}


# ---------------------------------------------------------------- node execution
def exec_node(node: dict, ctx: dict, run: WorkflowRun, s: Session, settings: Settings, attempt: int,
              transport: httpx.BaseTransport | None, logs: list) -> tuple[dict, list[str]]:
    t, cfg = node["type"], node.get("config") or {}
    if t == "trigger":
        return dict(run.input or {}), ["out"]
    if t == "http":
        out = do_http(cfg, ctx, settings, attempt, f"run{run.id}-{node['id']}", transport)
        return out, ["out"]
    if t == "ai":
        text = expr.render(str(cfg.get("input", "{{ trigger.text }}")), ctx)
        if not text.strip():
            raise StepFailure("AI step input is empty")
        out = ai.run_ai(settings, cfg["task"], text, cfg, transport)
        tokens = int(out.pop("_tokens", 0))
        run.ai_tokens += tokens
        run.cost_usd = round(run.cost_usd + tokens / 1000 * settings.ai_cost_per_1k_tokens, 6)
        out["provider"], out["fallback"] = out.pop("_provider"), out.pop("_fallback")
        if out["fallback"]:
            logs.append({"level": "warn", "msg": "provider failed, deterministic mock used"})
        return out, ["out"]
    if t == "condition":
        try:
            result = bool(expr.evaluate(cfg["expression"], ctx))
        except expr.ExprError as e:
            raise StepFailure(str(e)) from e
        return {"result": result, "expression": cfg["expression"]}, ["true" if result else "false"]
    if t == "transform":
        try:
            return {k: expr.evaluate(v, ctx) for k, v in cfg["mapping"].items()}, ["out"]
        except expr.ExprError as e:
            raise StepFailure(str(e)) from e
    if t == "delay":
        secs = min(float(cfg.get("seconds", 1)), settings.max_delay_s) * settings.delay_scale
        if secs > 0:
            time.sleep(secs)
        return {"waited_s": round(secs, 3), "configured_s": cfg.get("seconds", 1)}, ["out"]
    if t == "notify":
        if cfg.get("fail"):
            raise StepFailure("simulated notification provider failure")
        rec = expr.render(str(cfg.get("to", "ops-team")), ctx)
        subject = expr.render(str(cfg.get("subject", node.get("label", ""))), ctx)[:300]
        body = expr.render(str(cfg.get("message", "")), ctx)
        if s.query(Notification).filter_by(run_id=run.id, node_id=node["id"]).first() is None:
            s.add(Notification(org_id=run.org_id, run_id=run.id, node_id=node["id"], channel=cfg["channel"],
                               recipient=rec[:200], subject=subject, body=body))
        logs.append({"level": "info", "msg": f"{cfg['channel']} notification logged to outbox (not sent)"})
        return {"channel": cfg["channel"], "to": rec, "subject": subject, "delivered": False, "logged": True}, ["out"]
    if t == "approval":
        task = s.query(ApprovalTask).filter_by(run_id=run.id, node_id=node["id"]).first()
        if task is None:
            org = s.get(Organization, run.org_id)
            sla = float(cfg.get("sla_hours") or (org.approval_sla_hours if org else 8))
            payload = {k: ctx.get("steps", {}).get(k) for k in (cfg.get("show_steps") or [])} or {"trigger": ctx.get("trigger")}
            s.add(ApprovalTask(org_id=run.org_id, run_id=run.id, workflow_id=run.workflow_id, node_id=node["id"],
                               title=expr.render(str(cfg.get("title", node.get("label", "Approval"))), ctx)[:200],
                               instructions=str(cfg.get("instructions", "")), payload=payload,
                               due_at=now() + timedelta(hours=sla)))
            raise WaitForApproval()
        if task.status == "pending":
            raise WaitForApproval()
        return ({"decision": task.status, "comment": task.comment, "decided_by": task.decided_by},
                ["approved" if task.status == "approved" else "rejected"])
    raise StepFailure(f"unknown node type {t}")  # pragma: no cover - validate() rejects these


def execute_run(s: Session, run_id: int, settings: Settings, transport: httpx.BaseTransport | None = None) -> WorkflowRun:
    run = s.get(WorkflowRun, run_id)
    if run is None or run.status in ("succeeded", "failed", "cancelled"):
        return run
    defn = run.definition
    nodes = {n["id"]: n for n in defn["nodes"]}
    order = topo_order(defn)
    incoming: dict[str, list[dict]] = {i: [] for i in nodes}
    for e in defn["edges"]:
        incoming[e["target"]].append(e)
    steps = {st.node_id: st for st in s.query(StepRun).filter_by(run_id=run.id)}
    run.status = "running"
    run.started_at = run.started_at or now()
    s.commit()
    ctx: dict = {"trigger": run.input or {}, "steps": {}, "run": {"id": run.id, "workflow_id": run.workflow_id}}
    active: set[tuple[str, str]] = set()  # (source, handle)
    for seq, nid in enumerate(order):
        node = nodes[nid]
        st = steps.get(nid)
        if st is not None and st.status in DONE:
            if st.output is not None:
                ctx["steps"][nid] = st.output
            active.update((nid, h) for h in st.next_handles or [])
            continue
        is_active = node["type"] == "trigger" or any((e["source"], e.get("handle") or "out") in active for e in incoming[nid])
        if st is None:
            st = StepRun(run_id=run.id, node_id=nid, node_type=node["type"], label=node.get("label") or nid, seq=seq,
                         status="running", attempts=0, logs=[], next_handles=[], duration_ms=0)
            s.add(st)
        if not is_active:
            st.status, st.started_at, st.finished_at = "skipped", now(), now()
            st.logs = [{"level": "info", "msg": "branch not taken"}]
            s.commit()
            continue
        retries = int((node.get("config") or {}).get("retries", 0) or 0) if node["type"] in ("http", "ai", "transform", "notify") else 0
        backoff = float((node.get("config") or {}).get("backoff_s", 1.0) or 1.0)
        has_error_branch = any(e["source"] == nid and e.get("handle") == "error" for e in defn["edges"])
        st.input = {"trigger": ctx["trigger"], "config": node.get("config") or {}}
        st.started_at = st.started_at or now()
        logs = list(st.logs or [])
        t0 = time.monotonic()
        while True:
            st.attempts += 1
            try:
                out, handles = exec_node(node, ctx, run, s, settings, st.attempts, transport, logs)
                st.status, st.output, st.next_handles, st.error = "succeeded", out, handles, None
                logs.append({"level": "info", "msg": f"attempt {st.attempts} succeeded", "handles": handles})
                ctx["steps"][nid] = out
                active.update((nid, h) for h in handles)
                break
            except WaitForApproval:
                st.status = "waiting"
                st.attempts -= 1
                logs.append({"level": "info", "msg": "waiting for a human decision in the approval queue"})
                st.logs = logs
                run.status = "waiting_approval"
                s.commit()
                return run
            except (StepFailure, httpx.HTTPError) as exc:
                msg = str(exc) or type(exc).__name__
                logs.append({"level": "error", "msg": f"attempt {st.attempts} failed: {msg}"})
                if st.attempts <= retries:
                    delay = backoff * (2 ** (st.attempts - 1)) * settings.retry_backoff_scale
                    logs.append({"level": "warn", "msg": f"retrying in {backoff * (2 ** (st.attempts - 1)):.1f}s (exponential backoff)"})
                    if delay > 0:
                        time.sleep(min(delay, 30))
                    continue
                st.error = msg
                if has_error_branch:
                    st.status, st.next_handles = "handled", ["error"]
                    st.output = {"error": msg}
                    ctx["steps"][nid] = st.output
                    active.add((nid, "error"))
                    logs.append({"level": "warn", "msg": "routed to the error branch"})
                    break
                st.status = "failed"
                st.logs, st.finished_at = logs, now()
                st.duration_ms = int((time.monotonic() - t0) * 1000)
                run.status, run.error, run.failed_node, run.finished_at = "failed", msg, nid, now()
                run.cost_usd = round(run.cost_usd + settings.compute_cost_per_run, 6)
                s.add(DeadLetter(org_id=run.org_id, run_id=run.id, workflow_id=run.workflow_id, node_id=nid, error=msg,
                                 attempts=st.attempts, payload=mask({"input": run.input, "node": node.get("label")})))
                s.commit()
                log.info("run_failed", extra={"status": "failed", "entity_type": "run"})
                return run
        st.logs, st.finished_at = logs, now()
        st.duration_ms = (st.duration_ms or 0) + int((time.monotonic() - t0) * 1000)
        s.commit()
    run.status, run.finished_at = "succeeded", now()
    run.cost_usd = round(run.cost_usd + settings.compute_cost_per_run, 6)
    s.commit()
    return run


# ---------------------------------------------------------------- creating runs
def create_run(s: Session, wf: Workflow, trigger: str, payload: dict, actor_id: str | None,
               idempotency_key: str | None = None) -> tuple[WorkflowRun, bool]:
    """Returns (run, deduplicated). The same idempotency key for the same workflow returns the original run."""
    if idempotency_key:
        existing = s.query(WorkflowRun).filter_by(workflow_id=wf.id, idempotency_key=idempotency_key).first()
        if existing:
            return existing, True
    issues = validate(wf.definition)
    if issues:
        raise AppError(422, "Workflow definition is invalid", [{"detail": i} for i in issues])
    run = WorkflowRun(org_id=wf.org_id, workflow_id=wf.id, workflow_version=wf.version, definition=wf.definition,
                      status="queued", trigger=trigger, input=payload or {}, idempotency_key=idempotency_key,
                      created_by=actor_id)
    s.add(run)
    s.commit()
    return run, False


def create_replay(s: Session, old: WorkflowRun, wf: Workflow, actor_id: str | None) -> WorkflowRun:
    """New run on the CURRENT definition (so a fixed config is used) that reuses every step that succeeded before."""
    if old.status != "failed":
        raise AppError(409, "Only failed runs can be replayed")
    issues = validate(wf.definition)
    if issues:
        raise AppError(422, "Workflow definition is invalid", [{"detail": i} for i in issues])
    run = WorkflowRun(org_id=old.org_id, workflow_id=wf.id, workflow_version=wf.version, definition=wf.definition,
                      status="queued", trigger="replay", input=old.input, replay_of=old.id,
                      replay_from_node=old.failed_node, created_by=actor_id)
    s.add(run)
    s.flush()
    current = {n["id"] for n in wf.definition["nodes"]}
    for st in s.query(StepRun).filter_by(run_id=old.id).order_by(StepRun.seq):
        if st.status == "succeeded" and st.node_id in current and st.node_type not in ("approval",):
            s.add(StepRun(run_id=run.id, node_id=st.node_id, node_type=st.node_type, label=st.label, seq=st.seq,
                          status="reused", attempts=0, input=st.input, output=st.output, next_handles=st.next_handles,
                          logs=[{"level": "info", "msg": f"reused output from run #{old.id}"}],
                          started_at=now(), finished_at=now()))
    for dl in s.query(DeadLetter).filter_by(run_id=old.id, status="open"):
        dl.status, dl.resolved_at, dl.resolution_note = "replayed", now(), f"replayed as run #{run.id}"
    s.commit()
    return run
