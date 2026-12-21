# AI Workflow Automation Studio

A portfolio-grade **workflow automation platform**: design automations on a drag-and-drop canvas, mix deterministic steps with **AI steps** and **human approvals**, run them on a background worker with **retries, idempotency, error branches and a dead-letter list**, mine **event logs** to find what to automate next, and prove the value on an **ROI dashboard**.

> **Demo mode:** every company, person, invoice and number in this repository is **synthetic**. AI steps use a deterministic mock provider by default, HTTP steps call a built-in simulator on `*.example` hosts, and notify steps are **logged to an outbox and never sent**.

![ROI dashboard](screenshots/01-roi-dashboard.png)

## Summary

AI Workflow Automation Studio is an **AI agent automation** platform: teams design automations on a visual canvas that combine **AI steps** (classify, extract, summarize, draft), deterministic tool steps (HTTP, transform, condition, notify) and **human-in-the-loop approvals**, and a background worker executes them reliably with retries, idempotency, error branches, dead letters and replay. Every execution is recorded step by step and can be exported as an **agent execution trace & tool-call audit** (JSON or CSV) with AI provider details, approval decisions, retries, estimated tokens, cost and ROI figures. Process discovery mines event logs to find the next processes worth automating.

| Measured on the build machine | Result |
|---|---|
| Backend tests | **68 pytest passed, 98% coverage** (90% floor enforced in CI) |
| End-to-end tests (Playwright, Chromium) | **8 passed** |
| Frontend lint + build | clean |

## Highlights

| Area | What it does |
|---|---|
| **Visual builder** | React Flow canvas: drag (or click) steps from the palette, connect outputs, edit step config, validate, version on save, activate, test-run. |
| **Node types** | Trigger (manual / webhook / schedule), HTTP request, AI step (classify, extract, summarize, draft), condition (true/false), transform (safe expressions), human approval (approved/rejected), delay, notify (email/Slack, logged only). Every action step also has an **error** output. |
| **Execution engine** | DAG executor with per-step logs, **retries with exponential backoff**, **idempotency keys** (runs and outbound HTTP), **error branches**, **dead-letter list**, resumable runs (pause for approval, resume on decision) and **replay from the failed step** (reuses earlier successful outputs, runs on the current definition). |
| **Background worker** | In-process `asyncio.Queue` drained by N worker tasks; each run executes in a thread. Unfinished runs are re-enqueued on startup. A scheduler task starts schedule-triggered workflows. |
| **Run history** | Timeline of every step with status, attempts, duration, logs and input/output, with **PII masked** (emails, phones, card and ID numbers, sensitive keys). |
| **Process discovery** | Upload a CSV event log (or use the seeded ones): process **variants**, directly-follows graph with **waiting-time bottlenecks**, rework detection, **automation candidates with estimated ROI**, and **one-click draft workflow** from a variant. |
| **Templates** | 6 ready-to-run templates: invoice intake, lead routing, support ticket triage, employee onboarding, contract review approval, weekly report. |
| **Portability** | Export/import as JSON (`wfstudio/v1`) and **export to n8n** workflow JSON (trigger, HTTP, IF, Wait, Set, Slack, Email map natively; AI and approval steps become annotated NoOp placeholders). |
| **Trace & audit export** | `GET /api/runs/export?format=json\|csv` exports the step-by-step execution trace of the organization's runs (filters: `status`, `workflow_id`, `limit` up to 1000) and `GET /api/runs/{id}/trace` exports one run. Each step lists type, status, attempts, duration and PII-masked input/output; AI steps show provider and fallback flag; approval steps show the decision, approver, SLA result and wait time. The JSON export adds a summary (success rate, steps by type, AI steps, estimated tokens and cost, retries, runs with human approval, median approval wait, hours saved and value). The Run history page has **Export traces (JSON/CSV)** buttons that respect the status filter. |
| **ROI dashboard** | Runs, success rate, hours saved, value, cost per run, approval SLA (median time, % within SLA), value by workflow (Recharts). |
| **Security** | JWT auth with roles **admin / builder / approver / viewer**, strict org data isolation, audit log, **HMAC-SHA256 webhook signatures** with timestamp window, SSRF allow-list for HTTP steps, rate limiting, security headers. |

## Screenshots

| | |
|---|---|
| ![Builder](screenshots/02-builder-canvas.png) Builder canvas (invoice intake) | ![Templates](screenshots/03-template-gallery.png) Template gallery |
| ![Timeline](screenshots/04-run-timeline-pii-masked.png) Run timeline, PII masked | ![Approvals](screenshots/05-approval-queue.png) Approval queue |
| ![Dead letters](screenshots/06-dead-letters.png) Dead-letter list | ![Discovery](screenshots/07-process-discovery.png) Process discovery |
| ![Runs](screenshots/08-run-history.png) Run history | ![Trace export](screenshots/12-run-history-trace-export.png) Run history with agent trace export (JSON/CSV) |
| ![Dark](screenshots/09-roi-dashboard-dark.png) Dark mode | |
| ![Builder dark](screenshots/10-builder-dark.png) Builder, dark | ![Mobile](screenshots/11-mobile-dashboard.png) Mobile |

All screenshots are real Playwright captures of the running app.

## Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React + TS + Tailwind<br/>React Flow builder · Recharts]
  end
  subgraph API[FastAPI]
    R[Routers: auth · workflows · runs · approvals · discovery · hooks]
    E[Engine: validate DAG · execute steps · retries · error branches]
    W[Worker: asyncio.Queue + scheduler]
    X[Safe expressions · PII masking · n8n export]
  end
  DB[(PostgreSQL<br/>SQLAlchemy + Alembic)]
  AI[(OpenAI-compatible API<br/>optional; mock by default)]
  SIM[HTTP simulator *.example<br/>+ allow-listed hosts]
  EXT[External systems] -- HMAC-signed webhook --> R
  UI -- JWT --> R
  R --> DB
  R -- enqueue --> W --> E
  E --> DB
  E --> AI
  E --> SIM
  E -- notify --> OUT[(Outbox: logged, never sent)]
```

More detail: [ARCHITECTURE.md](ARCHITECTURE.md) · API reference: [docs/API.md](docs/API.md) · Security: [SECURITY.md](SECURITY.md)

## Run it locally

Requirements: Python 3.12+, Node 22, PostgreSQL 16/17.

```bash
# 1. database (example)
createuser wfstudio -P            # local password of your choice
createdb -O wfstudio wfstudio
export DATABASE_URL=postgresql+psycopg://wfstudio:<password>@localhost:5432/wfstudio

# 2. backend (demo mode seeds three fictional companies on startup)
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend && python -m app.cli migrate && uvicorn app.main:app --port 8250

# 3. frontend
cd frontend && npm ci && npm run dev        # http://localhost:5350 (proxies /api to :8250)
```

Docker: `cp .env.example .env && docker compose up --build` → http://localhost:8080. The Dockerfiles and compose file are included but **were not executed** in the build environment (no Docker available there).

### Demo personas

Each fictional company — **Harborline Logistics**, **Pinecrest Health Partners**, **Veridian Fintech** — has an admin, builder, approver and viewer. Pick one on the sign-in page.

### Sending a signed webhook

```bash
SECRET=...   # GET /api/workflows/{id}/webhook as a builder
TS=$(date +%s); BODY='{"text":"Refund for invoice INV-1"}'
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac "$SECRET" -hex | cut -d' ' -f2)
curl -X POST localhost:8250/api/hooks/1 -H "X-Timestamp: $TS" -H "X-Signature: sha256=$SIG" \
     -H "Idempotency-Key: evt-123" -H 'Content-Type: application/json' -d "$BODY"
```

## Tests

| Suite | Command | Result (measured on the build machine) |
|---|---|---|
| Backend (pytest, real PostgreSQL, Alembic schema) | `python -m pytest --cov=backend/app --cov-fail-under=90` | **62 passed, 98% coverage** |
| Same suite after the trace export feature (2026-12-20) | `python -m pytest --cov=backend/app --cov-fail-under=90` | **68 passed, 98% coverage** |
| End-to-end (Playwright, Chromium) | `cd tests/e2e && npx playwright test studio.spec.ts` | **7 passed** (8 passed on 2026-12-20, including the trace export test) |
| Frontend | `npm run lint && npm run build` | clean |
| Secret scan | gitleaks over full history (CI) | see CI |

CI (GitHub Actions) runs all four jobs on every push and enforces the 90% coverage floor.

## Expression language

Conditions and transforms use a small, **safe** expression language (parsed with Python `ast`, evaluated by a whitelist interpreter — no attribute access to Python objects, no imports, no loops):

```
(steps.extract.amount or 0) > 2500
steps.classify.label == 'urgent' and contains(trigger.text, 'refund')
'big' if trigger.amount > 10000 else 'small'
```

Functions: `len lower upper str int float round abs min max contains default`. Templates in notify/HTTP fields use `{{ expression }}`.

## Limitations (honest)

- **Docker was not run** in the build environment; the compose stack is untested.
- **AI steps were only tested against the deterministic mock and mocked HTTP transports**, never against a live provider.
- **HTTP steps** default to an in-process simulator on `*.example` hosts; real hosts need `HTTP_ALLOWLIST`. Notify steps never deliver anything.
- The **worker is in-process and single-instance** (asyncio queue + threads). Horizontal scaling would need a real broker (Redis/RQ, Celery, or Postgres `SKIP LOCKED`). Delays block a worker thread and are capped (`MAX_DELAY_S`).
- **Rate limiting is in-memory** per process.
- Webhook secrets are stored in the database in plain text (needed for HMAC verification); production should encrypt them with a KMS key.
- ROI and process-discovery savings are **heuristic estimates** with the assumptions shown in the UI.
- Archived demo runs older than 14 days keep a summary only (no step logs) and cannot be replayed.
- The n8n export covers simple node types; AI/approval steps and error outputs need manual configuration in n8n.
- All data is synthetic.

## Roadmap

- Postgres-backed job queue with `SKIP LOCKED` and multiple workers; durable timers for long delays
- Per-step secrets vault and OAuth connections for real SaaS APIs
- Loop/for-each and sub-workflow nodes; parallel branches with join semantics
- Approval routing rules (amount thresholds, delegation, escalation on SLA breach)
- OpenTelemetry traces per run; cost budgets and alerts
- n8n import, and Zapier/Make export

## License

MIT — see [LICENSE](LICENSE).
