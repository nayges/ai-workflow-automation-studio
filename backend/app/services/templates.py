"""Template gallery: six production-style workflows. Positions are laid out left-to-right for the canvas."""
from __future__ import annotations


def N(id, type, label, x, y, **config):
    return {"id": id, "type": type, "label": label, "position": {"x": x, "y": y}, "config": config}


def E(source, target, handle="out"):
    return {"id": f"e-{source}-{target}-{handle}", "source": source, "target": target, "handle": handle}


TEMPLATES = [
    {"key": "invoice-intake", "name": "Invoice intake", "category": "Finance", "manual_minutes_per_run": 12,
     "description": "Extract invoice fields with AI, auto-post small invoices to the ERP, route large ones to a human.",
     "sample_input": {"text": "Invoice INV-20431 from Northwind Supplies, total $4,820.00 due 2026-12-30. Contact ap@northwind.example", "vendor": "Northwind Supplies"},
     "definition": {"nodes": [
         N("trigger", "trigger", "Invoice received (webhook)", 0, 120, kind="webhook"),
         N("extract", "ai", "Extract invoice fields", 240, 120, task="extract", input="{{ trigger.text }}", fields=["invoice_number", "amount", "date", "email"], retries=2),
         N("check", "condition", "Amount over $2,500?", 480, 120, expression="(steps.extract.amount or 0) > 2500"),
         N("approve", "approval", "AP manager approval", 720, 20, title="Approve invoice {{ steps.extract.invoice_number }}", show_steps=["extract"], sla_hours=8),
         N("post", "http", "Post to ERP", 960, 120, method="POST", url="https://erp.example/api/invoices", body={"number": "{{ steps.extract.invoice_number }}", "amount": "{{ steps.extract.amount }}"}, retries=3, backoff_s=2),
         N("notify", "notify", "Notify AP channel", 1200, 120, channel="slack", to="#accounts-payable", message="Invoice {{ steps.extract.invoice_number }} posted ({{ steps.extract.amount }})."),
         N("rejected", "notify", "Tell vendor contact", 960, -60, channel="email", to="{{ steps.extract.email }}", subject="Invoice on hold", message="Invoice {{ steps.extract.invoice_number }} needs clarification."),
     ], "edges": [E("trigger", "extract"), E("extract", "check"), E("check", "approve", "true"), E("check", "post", "false"),
                  E("approve", "post", "approved"), E("approve", "rejected", "rejected"), E("post", "notify")]}},
    {"key": "lead-routing", "name": "Lead routing", "category": "Sales", "manual_minutes_per_run": 6,
     "description": "Score inbound leads, route enterprise leads to an AE in the CRM and nurture the rest.",
     "sample_input": {"text": "Hi, we need an enterprise plan for 400 seats and would like a demo and pricing.", "company": "Globex", "employees": 400},
     "definition": {"nodes": [
         N("trigger", "trigger", "Form submitted (webhook)", 0, 100, kind="webhook"),
         N("classify", "ai", "Classify intent", 240, 100, task="classify", input="{{ trigger.text }}", labels=["sales", "technical", "billing"], retries=1),
         N("score", "transform", "Compute lead score", 480, 100, mapping={"score": "(50 if steps.classify.label == 'sales' else 10) + min(int(default(trigger.employees, 0)) / 10, 50)", "company": "trigger.company"}),
         N("is_hot", "condition", "Score >= 60?", 720, 100, expression="steps.score.score >= 60"),
         N("crm", "http", "Create CRM opportunity", 960, 20, method="POST", url="https://crm.example/api/opportunities", body={"company": "{{ steps.score.company }}", "score": "{{ steps.score.score }}"}, retries=2),
         N("ae", "notify", "Alert account exec", 1200, 20, channel="slack", to="#sales-enterprise", message="Hot lead {{ steps.score.company }} (score {{ steps.score.score }})"),
         N("nurture", "http", "Add to nurture list", 960, 200, method="POST", url="https://marketing.example/api/nurture", body={"company": "{{ steps.score.company }}"}),
     ], "edges": [E("trigger", "classify"), E("classify", "score"), E("score", "is_hot"), E("is_hot", "crm", "true"),
                  E("crm", "ae"), E("is_hot", "nurture", "false")]}},
    {"key": "support-triage", "name": "Support ticket triage", "category": "Customer support", "manual_minutes_per_run": 8,
     "description": "Classify tickets, draft a reply with AI, escalate urgent ones and fall back to a human queue on errors.",
     "sample_input": {"text": "Our login is broken and the API returns an error since this morning. This is urgent!", "customer": "Initech", "email": "it@initech.example"},
     "definition": {"nodes": [
         N("trigger", "trigger", "Ticket created (webhook)", 0, 100, kind="webhook"),
         N("classify", "ai", "Classify ticket", 240, 100, task="classify", input="{{ trigger.text }}", labels=["urgent", "technical", "billing", "sales"], retries=2),
         N("draft", "ai", "Draft first reply", 480, 100, task="draft", input="{{ trigger.text }}", tone="empathetic"),
         N("urgent", "condition", "Urgent?", 720, 100, expression="steps.classify.label == 'urgent'"),
         N("page", "notify", "Page on-call", 960, 0, channel="slack", to="#support-oncall", message="Urgent ticket from {{ trigger.customer }}"),
         N("helpdesk", "http", "Update helpdesk", 960, 180, method="PATCH", url="https://helpdesk.example/api/tickets", body={"category": "{{ steps.classify.label }}", "draft": "{{ steps.draft.draft }}"}, retries=3),
         N("fallback", "notify", "Route to human queue", 1200, 280, channel="email", to="support-leads@company.example", subject="Ticket needs manual triage", message="Helpdesk update failed for {{ trigger.customer }}"),
     ], "edges": [E("trigger", "classify"), E("classify", "draft"), E("draft", "urgent"), E("urgent", "page", "true"),
                  E("urgent", "helpdesk", "false"), E("page", "helpdesk"), E("helpdesk", "fallback", "error")]}},
    {"key": "employee-onboarding", "name": "Employee onboarding", "category": "HR", "manual_minutes_per_run": 45,
     "description": "Provision accounts, wait for manager sign-off on access, then send the welcome pack.",
     "sample_input": {"name": "Jordan Lee", "email": "jordan.lee@company.example", "department": "Finance", "start_date": "2027-01-04"},
     "definition": {"nodes": [
         N("trigger", "trigger", "New hire (manual)", 0, 100, kind="manual"),
         N("profile", "transform", "Build profile", 240, 100, mapping={"username": "lower(trigger.name)", "dept": "upper(trigger.department)"}),
         N("accounts", "http", "Create accounts (IdP)", 480, 100, method="POST", url="https://idp.example/api/users", body={"name": "{{ trigger.name }}", "dept": "{{ steps.profile.dept }}"}, retries=3),
         N("access", "approval", "Manager approves access", 720, 100, title="Approve access for {{ trigger.name }}", show_steps=["profile"], sla_hours=24),
         N("wait", "delay", "Wait for propagation", 960, 100, seconds=2),
         N("welcome", "notify", "Send welcome email", 1200, 100, channel="email", to="{{ trigger.email }}", subject="Welcome aboard!", message="Hi {{ trigger.name }}, your accounts are ready for {{ trigger.start_date }}."),
     ], "edges": [E("trigger", "profile"), E("profile", "accounts"), E("accounts", "access"), E("access", "wait", "approved"), E("wait", "welcome")]}},
    {"key": "contract-review", "name": "Contract review approval", "category": "Legal", "manual_minutes_per_run": 30,
     "description": "Summarize a contract, flag legal risk, and require legal approval before e-signature.",
     "sample_input": {"text": "This Master Services Agreement includes unlimited liability and an indemnification clause. The customer may terminate at any time.", "counterparty": "Umbrella Corp", "value": 120000},
     "definition": {"nodes": [
         N("trigger", "trigger", "Contract uploaded", 0, 100, kind="manual"),
         N("summary", "ai", "Summarize contract", 240, 100, task="summarize", input="{{ trigger.text }}", max_sentences=2),
         N("risk", "ai", "Classify risk", 480, 100, task="classify", input="{{ trigger.text }}", labels=["legal", "billing", "sales"]),
         N("legal", "approval", "Legal approval", 720, 100, title="Review contract with {{ trigger.counterparty }}", show_steps=["summary", "risk"], sla_hours=48),
         N("sign", "http", "Send for e-signature", 960, 20, method="POST", url="https://esign.example/api/envelopes", body={"counterparty": "{{ trigger.counterparty }}"}, retries=2),
         N("back", "notify", "Return to requester", 960, 200, channel="email", to="sales-ops@company.example", subject="Contract changes requested", message="Legal requested changes: {{ steps.legal.comment }}"),
     ], "edges": [E("trigger", "summary"), E("summary", "risk"), E("risk", "legal"), E("legal", "sign", "approved"), E("legal", "back", "rejected")]}},
    {"key": "weekly-report", "name": "Weekly report", "category": "Operations", "manual_minutes_per_run": 60,
     "description": "Every week: pull KPIs, summarize them with AI and post the digest to Slack.",
     "sample_input": {"text": "Revenue grew 4% week over week. Ticket backlog fell to 38. Two incidents were resolved within SLA."},
     "definition": {"nodes": [
         N("trigger", "trigger", "Every Monday (schedule)", 0, 100, kind="schedule", interval_minutes=10080),
         N("kpis", "http", "Fetch KPIs", 240, 100, method="GET", url="https://bi.example/api/kpis/weekly", retries=2),
         N("summary", "ai", "Summarize the week", 480, 100, task="summarize", input="{{ default(trigger.text, 'Weekly KPIs fetched.') }}", max_sentences=3),
         N("post", "notify", "Post digest", 720, 100, channel="slack", to="#leadership", message="Weekly digest: {{ steps.summary.summary }}"),
     ], "edges": [E("trigger", "kpis"), E("kpis", "summary"), E("summary", "post")]}},
]
BY_KEY = {t["key"]: t for t in TEMPLATES}
