"""Agent execution trace & tool-call audit export.

Turns stored runs into a step-by-step trace: every step (tool call) with its type, status, attempts and duration,
the AI steps with provider, fallback flag and estimated tokens, the human-in-the-loop approval decisions, and
per-run cost / ROI figures. Step inputs and outputs are PII-masked with the same rules as the run timeline.
Everything is read from PostgreSQL; nothing is re-executed.
"""
from __future__ import annotations

import csv
import io
import json
import statistics
from datetime import datetime

from .pii import mask

EXPORT_VERSION = "1.0"

CSV_COLUMNS = [
    "run_id", "workflow_id", "workflow_name", "run_status", "trigger", "step_seq", "node_id", "node_type", "label",
    "step_status", "attempts", "duration_ms", "ai_provider", "ai_fallback", "run_ai_tokens", "approval_status",
    "approval_decided_by", "approval_wait_minutes", "error", "output",
]


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dur(a, b):
    return int((b - a).total_seconds() * 1000) if a and b else None


def step_trace(st, approval=None) -> dict:
    out = st.output if isinstance(st.output, dict) else {}
    is_ai = st.node_type == "ai"
    row = {
        "seq": st.seq, "node_id": st.node_id, "node_type": st.node_type, "label": st.label, "status": st.status,
        "attempts": st.attempts, "duration_ms": st.duration_ms, "started_at": _iso(st.started_at),
        "finished_at": _iso(st.finished_at), "error": st.error,
        "ai": {"provider": out.get("provider", out.get("_provider")), "fallback": out.get("fallback", out.get("_fallback"))}
        if is_ai else None,
        "approval": None,
        "input": mask(st.input), "output": mask(st.output),
    }
    if approval is not None:
        wait = ((approval.decided_at - approval.created_at).total_seconds() / 60) if approval.decided_at else None
        row["approval"] = {
            "status": approval.status, "decided_by": approval.decided_by, "decided_at": _iso(approval.decided_at),
            "due_at": _iso(approval.due_at), "within_sla": (approval.decided_at <= approval.due_at) if approval.decided_at else None,
            "wait_minutes": round(wait, 1) if wait is not None else None,
        }
    return row


def run_trace(run, workflow, steps: list, approvals: dict, hourly_cost: float) -> dict:
    trace = [step_trace(st, approvals.get((run.id, st.node_id))) for st in steps]
    ai_steps = [t for t in trace if t["ai"] is not None]
    appr = [t["approval"] for t in trace if t["approval"] is not None]
    minutes = workflow.manual_minutes_per_run if workflow is not None else 0.0
    hours = minutes / 60 if run.status == "succeeded" else 0.0
    return {
        "run_id": run.id, "workflow_id": run.workflow_id, "workflow_name": workflow.name if workflow else "",
        "workflow_version": run.workflow_version, "status": run.status, "trigger": run.trigger,
        "replay_of": run.replay_of, "created_at": _iso(run.created_at), "finished_at": _iso(run.finished_at),
        "duration_ms": _dur(run.started_at, run.finished_at), "error": run.error, "failed_node": run.failed_node,
        "steps_retained": run.steps_retained,
        "metrics": {
            "steps": len(trace), "ai_steps": len(ai_steps),
            "ai_tokens": run.ai_tokens, "cost_usd": round(run.cost_usd, 6),
            "retries": sum(max(0, (t["attempts"] or 0) - 1) for t in trace),
            "failed_steps": sum(1 for t in trace if t["status"] == "failed"),
            "handled_steps": sum(1 for t in trace if t["status"] == "handled"),
            "approvals": len(appr), "approvals_pending": sum(1 for a in appr if a["status"] == "pending"),
            "human_in_the_loop": bool(appr),
            "hours_saved": round(hours, 3), "value_usd": round(hours * hourly_cost, 2),
        },
        "trace": trace,
    }


def summarize(runs: list[dict]) -> dict:
    done = [r for r in runs if r["status"] in ("succeeded", "failed")]
    ok = [r for r in done if r["status"] == "succeeded"]
    durs = [r["duration_ms"] for r in runs if r["duration_ms"] is not None]
    waits = [a["wait_minutes"] for r in runs for t in r["trace"] if (a := t["approval"]) and a["wait_minutes"] is not None]
    by_type: dict[str, int] = {}
    for r in runs:
        for t in r["trace"]:
            by_type[t["node_type"]] = by_type.get(t["node_type"], 0) + 1
    return {
        "runs": len(runs), "finished_runs": len(done), "succeeded": len(ok),
        "failed": sum(1 for r in done if r["status"] == "failed"),
        "success_rate_pct": round(100 * len(ok) / len(done), 1) if done else None,
        "steps": sum(r["metrics"]["steps"] for r in runs),
        "steps_by_type": dict(sorted(by_type.items())),
        "ai_steps": sum(r["metrics"]["ai_steps"] for r in runs),
        "ai_tokens": sum(r["metrics"]["ai_tokens"] or 0 for r in runs),
        "cost_usd": round(sum(r["metrics"]["cost_usd"] for r in runs), 4),
        "retries": sum(r["metrics"]["retries"] for r in runs),
        "runs_with_human_approval": sum(1 for r in runs if r["metrics"]["human_in_the_loop"]),
        "approvals_pending": sum(r["metrics"]["approvals_pending"] for r in runs),
        "approval_median_wait_minutes": round(statistics.median(waits), 1) if waits else None,
        "duration_p50_ms": round(statistics.median(durs)) if durs else None,
        "hours_saved": round(sum(r["metrics"]["hours_saved"] for r in runs), 2),
        "value_usd": round(sum(r["metrics"]["value_usd"] for r in runs), 2),
    }


def build_export(org_name: str, hourly_cost: float, filters: dict, runs: list[dict], generated_at: datetime) -> dict:
    return {
        "export_version": EXPORT_VERSION,
        "generated_at": generated_at.isoformat(),
        "organization": org_name,
        "filters": filters,
        "summary": summarize(runs),
        "runs": runs,
        "notes": [
            "Step inputs and outputs are PII-masked (emails, phones, card/ID numbers, sensitive keys).",
            "AI token counts and costs are estimates; hours saved = successful runs x manual minutes per run.",
            "All demo data is synthetic.",
        ],
    }


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)
    s = str(v)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def export_csv(runs: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in runs:
        base = [r["run_id"], r["workflow_id"], r["workflow_name"], r["status"], r["trigger"]]
        if not r["trace"]:
            w.writerow([_cell(v) for v in base + ["", "", "", "", "", "", "", "", "", "", "", "", "", "", ""]])
        for t in r["trace"]:
            ai, ap = t["ai"] or {}, t["approval"] or {}
            row = base + [t["seq"], t["node_id"], t["node_type"], t["label"], t["status"], t["attempts"],
                          t["duration_ms"], ai.get("provider"), ai.get("fallback"), r["metrics"]["ai_tokens"],
                          ap.get("status"), ap.get("decided_by"), ap.get("wait_minutes"), t["error"], t["output"]]
            w.writerow([_cell(v) for v in row])
    return buf.getvalue()
