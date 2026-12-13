# Architecture

## Components
- **frontend/** — React 19 + TypeScript + Tailwind 4, React Flow (`@xyflow/react`) for the builder, Recharts for charts. Talks to `/api` with a bearer JWT kept in sessionStorage.
- **backend/app/routers** — `system` (health, meta, login, audit), `workflows` (CRUD, templates, import/export, manual runs, webhook secret, signed inbound hooks), `runs` (history, timeline, replay, approvals, dead letters, outbox, dashboard), `discovery` (datasets, analysis, draft workflow).
- **backend/app/services/engine.py** — definition validation (one trigger, known types, valid handles, DAG, reachability, expression syntax) and the executor.
- **services/worker.py** — `asyncio.Queue` + N consumer tasks + scheduler task; runs execute via `asyncio.to_thread`.
- **services/expr.py** — safe expression interpreter. **services/pii.py** — masking for API output. **services/ai.py** — mock + OpenAI-compatible provider with fallback. **services/discovery.py** — process mining. **services/n8n.py** — export.

## Execution model
1. A run is created (manual, webhook, schedule or replay) with a **snapshot** of the workflow definition. An `Idempotency-Key` (unique per workflow) returns the existing run instead of creating a duplicate.
2. The worker walks nodes in topological order. A node runs only if one of its incoming edges is *active*; otherwise it is recorded as `skipped`.
3. Each step emits handles: `out`, `true/false`, `approved/rejected`, or `error`. Retries use `backoff_s * 2^(attempt-1)`. Outbound HTTP calls carry `Idempotency-Key: run{id}-{node}`; notifications are unique per (run, node), so resumed runs never double-notify.
4. A failure with an `error` edge is `handled` and the run continues; without one, the run fails and a **dead letter** is written.
5. Approval steps create an `ApprovalTask` and the run pauses (`waiting_approval`). Deciding re-enqueues the run; finished steps are not executed again.
6. **Replay** creates a new run on the current definition, copies successful steps as `reused`, and executes from the failed step.

## Data model
`organizations, users, workflows, workflow_runs, step_runs, approval_tasks, dead_letters, notifications, process_datasets, process_events, audit_events` — every business row carries `org_id`; every query filters by the caller's org, and cross-org ids return 404.
