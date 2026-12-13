"""Process discovery from an event log (case_id, activity, timestamp[, resource]).

Mines process variants, a directly-follows graph with waiting times (bottlenecks), rework, and ranks activities as
automation candidates with an *estimated* ROI. Every assumption used in the estimate is returned with the result.
"""
from __future__ import annotations

import csv
import io
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone

from .errors import AppError

MAX_ROWS = 20000
# (keyword, category, manual minutes per occurrence, automatable share, suggested node type, build cost USD)
RULES = [
    (("enter", "key in", "copy", "record", "update", "register", "create"), "data entry", 6, 0.85, "http", 4000),
    (("check", "verify", "validate", "match", "review"), "validation", 5, 0.6, "ai", 6000),
    (("send", "notify", "email", "inform", "remind"), "communication", 3, 0.95, "notify", 1500),
    (("approve", "sign", "authorize"), "approval", 4, 0.5, "approval", 3000),
    (("classify", "categorize", "triage", "route", "assign"), "triage", 4, 0.8, "ai", 5000),
    (("extract", "read", "scan", "receive"), "document intake", 5, 0.75, "ai", 6000),
]
DEFAULT_RULE = ("other", 5, 0.3, "transform", 5000)


def parse_csv(text: str) -> list[dict]:
    if not text or not text.strip():
        raise AppError(422, "The CSV is empty")
    reader = csv.DictReader(io.StringIO(text.strip()))
    cols = {c.strip().lower(): c for c in (reader.fieldnames or [])}
    missing = [c for c in ("case_id", "activity", "timestamp") if c not in cols]
    if missing:
        raise AppError(422, f"CSV is missing required columns: {', '.join(missing)}")
    rows = []
    for i, r in enumerate(reader, start=2):
        if len(rows) >= MAX_ROWS:
            raise AppError(422, f"CSV has more than {MAX_ROWS} rows")
        case, act, ts = (r.get(cols["case_id"]) or "").strip(), (r.get(cols["activity"]) or "").strip(), (r.get(cols["timestamp"]) or "").strip()
        if not case or not act or not ts:
            raise AppError(422, f"Row {i}: case_id, activity and timestamp are required")
        try:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AppError(422, f"Row {i}: timestamp '{ts[:40]}' is not ISO-8601") from exc
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        rows.append({"case_id": case[:80], "activity": act[:120], "timestamp": t,
                     "resource": (r.get(cols["resource"]) or "").strip()[:80] if "resource" in cols else ""})
    if not rows:
        raise AppError(422, "The CSV has a header but no events")
    return rows


def classify_activity(name: str) -> tuple:
    low = name.lower()
    for keys, cat, minutes, share, node, cost in RULES:
        if any(k in low for k in keys):
            return cat, minutes, share, node, cost
    return DEFAULT_RULE


def analyze(events: list[dict], hourly_cost: float) -> dict:
    cases: dict[str, list[dict]] = defaultdict(list)
    for e in events:
        cases[e["case_id"]].append(e)
    for evs in cases.values():
        evs.sort(key=lambda e: e["timestamp"])
    variants = Counter(tuple(e["activity"] for e in evs) for evs in cases.values())
    durations = {c: (evs[-1]["timestamp"] - evs[0]["timestamp"]).total_seconds() / 3600 for c, evs in cases.items()}
    edges: dict[tuple[str, str], list[float]] = defaultdict(list)
    act_count, act_cases, act_res = Counter(), defaultdict(set), defaultdict(set)
    rework = Counter()
    for c, evs in cases.items():
        seen = Counter()
        for i, e in enumerate(evs):
            act_count[e["activity"]] += 1
            act_cases[e["activity"]].add(c)
            if e["resource"]:
                act_res[e["activity"]].add(e["resource"])
            seen[e["activity"]] += 1
            if seen[e["activity"]] == 2:
                rework[e["activity"]] += 1
            if i:
                edges[(evs[i - 1]["activity"], e["activity"])].append(
                    (e["timestamp"] - evs[i - 1]["timestamp"]).total_seconds() / 3600)
    n_cases = len(cases)
    span_days = max(1.0, (max(e["timestamp"] for e in events) - min(e["timestamp"] for e in events)).total_seconds() / 86400)
    yearly = 365 / span_days
    dfg = sorted(({"from": a, "to": b, "count": len(w), "median_wait_h": round(statistics.median(w), 2),
                   "mean_wait_h": round(statistics.fmean(w), 2)} for (a, b), w in edges.items()),
                 key=lambda d: (-d["count"], d["from"], d["to"]))
    bottlenecks = sorted(dfg, key=lambda d: (-d["median_wait_h"], d["from"]))[:5]
    candidates = []
    for act, cnt in act_count.items():
        cat, minutes, share, node, cost = classify_activity(act)
        annual = cnt * yearly
        hours = annual * minutes / 60 * share
        savings = hours * hourly_cost
        score = round(min(100, 40 * share + 30 * len(act_cases[act]) / n_cases + 30 * min(1, annual / 5000)), 1)
        candidates.append({"activity": act, "category": cat, "occurrences": cnt, "case_share": round(len(act_cases[act]) / n_cases, 3),
                           "resources": len(act_res[act]), "rework_cases": rework[act], "suggested_node": node,
                           "automation_score": score, "annual_volume": round(annual), "annual_hours_saved": round(hours, 1),
                           "annual_savings": round(savings), "build_cost": cost,
                           "roi_pct": round((savings - cost) / cost * 100, 1),
                           "payback_months": round(cost / (savings / 12), 1) if savings > 0 else None})
    candidates.sort(key=lambda c: (-c["automation_score"], -c["annual_savings"], c["activity"]))
    total = sum(variants.values())
    return {"cases": n_cases, "events": len(events), "activities": len(act_count), "span_days": round(span_days, 1),
            "median_case_hours": round(statistics.median(durations.values()), 2),
            "variants": [{"rank": i + 1, "path": list(v), "cases": c, "share": round(c / total, 3),
                          "median_hours": round(statistics.median([durations[k] for k, evs in cases.items() if tuple(e['activity'] for e in evs) == v]), 2)}
                         for i, (v, c) in enumerate(sorted(variants.items(), key=lambda kv: (-kv[1], kv[0]))[:10])],
            "variant_count": len(variants), "dfg": dfg, "bottlenecks": bottlenecks, "candidates": candidates,
            "assumptions": {"hourly_cost": hourly_cost, "annualization_factor": round(yearly, 2),
                            "note": "Manual minutes, automatable share and build cost come from per-category heuristics "
                                    "(see services/discovery.py RULES). Treat ROI as a directional estimate."}}


def draft_from_variant(name: str, path: list[str]) -> dict:
    """Turn a mined variant into a draft workflow: one suggested node per activity, chained after a webhook trigger."""
    nodes = [{"id": "trigger", "type": "trigger", "label": f"{path[0]} (webhook)", "position": {"x": 0, "y": 100},
              "config": {"kind": "webhook"}}]
    edges, prev = [], "trigger"
    for i, act in enumerate(path[1:12], start=1):
        _, _, _, node, _ = classify_activity(act)
        nid = f"s{i}"
        cfg = {"http": {"method": "POST", "url": "https://system.example/api/records", "retries": 2},
               "ai": {"task": "classify", "input": "{{ trigger.text }}", "labels": ["standard", "exception"]},
               "notify": {"channel": "email", "to": "process-owner@company.example", "message": f"{act} done"},
               "approval": {"title": act, "sla_hours": 8},
               "transform": {"mapping": {"step": repr(act)}}}[node]
        nodes.append({"id": nid, "type": node, "label": act, "position": {"x": 240 * i, "y": 100}, "config": cfg})
        edges.append({"id": f"e-{prev}-{nid}", "source": prev, "target": nid,
                      "handle": "approved" if nodes[-2]["type"] == "approval" else "out"})
        prev = nid
    return {"nodes": nodes, "edges": edges}
