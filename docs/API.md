# API

Interactive docs: `/docs` (OpenAPI). All endpoints except health/meta/login/hooks need `Authorization: Bearer <jwt>`.

| Method | Path | Roles | Purpose |
|---|---|---|---|
| GET | /api/health, /api/meta | public | liveness, demo personas |
| POST | /api/auth/login, /api/auth/demo-login | public | JWT (demo-login only in demo mode) |
| GET | /api/auth/me | any | current user |
| GET/POST | /api/workflows | any / builder | list, create |
| GET/PATCH | /api/workflows/{id} | any / builder | read (with validation issues), update definition/status (versioned) |
| POST | /api/workflows/validate | any | validate a definition |
| GET | /api/templates · POST /api/templates/{key}/use | any / builder | gallery, instantiate |
| GET | /api/workflows/{id}/export, /export/n8n | any | JSON (wfstudio/v1), n8n JSON |
| GET | /api/runs/export?format=json\|csv&status=&workflow_id=&limit= | any | Agent execution trace export for the organization's runs (download) |
| GET | /api/runs/{id}/trace?format=json\|csv | any | Step-by-step execution trace of one run (download) |
| POST | /api/workflows/import | builder | import wfstudio/v1 JSON |
| POST | /api/workflows/{id}/run | builder | manual run (optional `Idempotency-Key` header) |
| GET | /api/workflows/{id}/webhook · POST …/webhook/rotate | builder | webhook URL + secret (audited), rotate |
| POST | /api/hooks/{id} | HMAC | inbound webhook: `X-Timestamp`, `X-Signature: sha256=hex(HMAC(secret, ts + "." + body))`, optional `Idempotency-Key` |
| GET | /api/runs, /api/runs/{id} | any | history, PII-masked timeline |
| POST | /api/runs/{id}/replay | builder | replay a failed run from the failed step |
| GET | /api/approvals?status= | any | approval queue |
| POST | /api/approvals/{id}/decide | approver | approve / reject (+comment) |
| GET | /api/dead-letters?status= · POST /api/dead-letters/{id}/resolve | any / builder | DLQ |
| GET | /api/notifications | any | outbox (logged only) |
| GET | /api/dashboard | any | ROI KPIs + weekly series |
| GET/POST | /api/discovery/datasets | any / builder | list, upload CSV |
| GET | /api/discovery/datasets/{id}/analysis | any | variants, bottlenecks, candidates |
| POST | /api/discovery/datasets/{id}/draft-workflow | builder | draft workflow from a variant |
| GET | /api/audit | admin | audit log |

"builder" = admin or builder; "approver" = admin or approver.
