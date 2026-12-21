# Changelog

## 1.1.0 - 2026-12-20
- Agent execution trace & tool-call audit export: `GET /api/runs/export` (JSON/CSV, filters by status, workflow and limit) and `GET /api/runs/{id}/trace`, with AI step provider/fallback, human approval decisions and SLA, retries, estimated tokens, cost and ROI summary; step inputs/outputs PII-masked.
- Run history page: "Export traces (JSON)" and "Export traces (CSV)" buttons that follow the status filter.
- 6 new pytest tests and 1 new Playwright test for the export.

## 1.0.0 - 2026-12-13
- Initial release: visual builder, execution engine, approvals, dead letters, process discovery, templates, n8n export, ROI dashboard.
