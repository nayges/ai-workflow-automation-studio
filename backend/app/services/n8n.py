"""Export to n8n's workflow JSON. Simple node types map to built-in n8n nodes; AI and approval steps have no
1:1 equivalent and are exported as NoOp placeholders listed under 'unsupported'."""
from __future__ import annotations

MAP = {
    ("trigger", "manual"): ("n8n-nodes-base.manualTrigger", 1),
    ("trigger", "webhook"): ("n8n-nodes-base.webhook", 2),
    ("trigger", "schedule"): ("n8n-nodes-base.scheduleTrigger", 1.2),
    ("http", None): ("n8n-nodes-base.httpRequest", 4.2),
    ("condition", None): ("n8n-nodes-base.if", 2),
    ("delay", None): ("n8n-nodes-base.wait", 1.1),
    ("transform", None): ("n8n-nodes-base.set", 3.4),
    ("notify", "slack"): ("n8n-nodes-base.slack", 2.2),
    ("notify", "email"): ("n8n-nodes-base.emailSend", 2.1),
}


def _params(n: dict) -> dict:
    t, c = n["type"], n.get("config") or {}
    if t == "trigger" and c.get("kind") == "webhook":
        return {"httpMethod": "POST", "path": n["id"]}
    if t == "trigger" and c.get("kind") == "schedule":
        return {"rule": {"interval": [{"field": "minutes", "minutesInterval": int(c.get("interval_minutes", 60))}]}}
    if t == "http":
        return {"method": c.get("method", "GET"), "url": c.get("url", ""), "sendBody": bool(c.get("body"))}
    if t == "condition":
        return {"conditions": {"conditions": [{"leftValue": "={{ " + c.get("expression", "") + " }}", "operator": {"type": "boolean", "operation": "true"}}]}}
    if t == "delay":
        return {"amount": c.get("seconds", 1), "unit": "seconds"}
    if t == "transform":
        return {"assignments": {"assignments": [{"name": k, "value": "={{ " + v + " }}", "type": "string"} for k, v in (c.get("mapping") or {}).items()]}}
    if t == "notify" and c.get("channel") == "slack":
        return {"channel": c.get("to", ""), "text": c.get("message", "")}
    if t == "notify":
        return {"toEmail": c.get("to", ""), "subject": c.get("subject", ""), "text": c.get("message", "")}
    return {}


def export_n8n(name: str, defn: dict) -> dict:
    nodes, unsupported, names = [], [], {}
    for n in defn["nodes"]:
        c = n.get("config") or {}
        key = (n["type"], c.get("kind", "manual")) if n["type"] == "trigger" else (n["type"], c.get("channel")) if n["type"] == "notify" else (n["type"], None)
        label = n.get("label") or n["id"]
        while label in names.values():
            label += " "
        names[n["id"]] = label
        if key in MAP:
            typ, ver = MAP[key]
            nodes.append({"id": n["id"], "name": label, "type": typ, "typeVersion": ver,
                          "position": [int(n.get("position", {}).get("x", 0)), int(n.get("position", {}).get("y", 0))],
                          "parameters": _params(n)})
        else:
            unsupported.append({"node": n["id"], "type": n["type"]})
            nodes.append({"id": n["id"], "name": label, "type": "n8n-nodes-base.noOp", "typeVersion": 1,
                          "position": [int(n.get("position", {}).get("x", 0)), int(n.get("position", {}).get("y", 0))],
                          "parameters": {}, "notes": f"Unsupported in n8n export: {n['type']} step. Configure manually.",
                          "notesInFlow": True})
    connections: dict = {}
    for e in defn["edges"]:
        src = names[e["source"]]
        idx = 1 if e.get("handle") in ("false", "rejected") else 0
        if e.get("handle") == "error":
            continue  # n8n models error outputs per node setting; documented as not exported
        main = connections.setdefault(src, {"main": []})["main"]
        while len(main) <= idx:
            main.append([])
        main[idx].append({"node": names[e["target"]], "type": "main", "index": 0})
    return {"name": name, "nodes": nodes, "connections": connections, "active": False,
            "settings": {"executionOrder": "v1"}, "meta": {"exportedBy": "ai-workflow-automation-studio"},
            "unsupported": unsupported}
