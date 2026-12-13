# Security

- **Auth:** HS256 JWT (issuer + expiry checked); role and org are re-read from the DB on every request. Production refuses to start issuing tokens without a 32+ char `JWT_SECRET`. Demo one-click login exists only in `APP_MODE=demo` and must be bound to localhost.
- **Roles:** admin, builder (edit/run/import/replay/discovery), approver (decide approvals), viewer (read-only). Audit log is admin-only.
- **Tenant isolation:** every query is scoped by `org_id`; other tenants' ids return 404.
- **Webhooks:** HMAC-SHA256 over `timestamp.body`, constant-time compare, 5-minute timestamp window, identical 401 for unknown workflow and bad signature, secrets rotatable and every view audited.
- **SSRF:** HTTP steps only reach `*.example` (simulated in-process) or hosts in `HTTP_ALLOWLIST`; redirects are not followed.
- **Expressions:** whitelist AST interpreter; no attribute access to Python objects, no calls outside a fixed list, length-limited.
- **PII:** run inputs/outputs, approvals, dead letters and outbox entries are masked in API responses. Logs are structured JSON with whitelisted fields only (no payloads, prompts or headers).
- **Hardening:** rate limiting (stricter on login), body size limit, security headers/CSP, CORS allow-list, PBKDF2 password hashing.
- **Secrets:** none in the repo; `.env` is git-ignored and CI runs gitleaks on the full history.

Known gaps: in-memory rate limiter, webhook secrets stored unencrypted, single-instance worker. Report issues via a private GitHub security advisory.
