# STATUS — ai-workflow-automation-studio (resume file)

Target repo: nayges/ai-workflow-automation-studio (public). Checked 2026-12-13: did not exist (nor ai-automation-studio).
DB: Postgres 17 cluster /home/box/pgdata-abta port 5433 (start: /usr/lib/postgresql/17/bin/pg_ctl -D /home/box/pgdata-abta -l /home/box/pgdata-abta.log -o "-p 5433 -k /tmp" start).
Role wfstudio / wfstudio_local_dev; DBs wfstudio, wfstudio_test, wfstudio_e2e. Superuser for admin tasks: psql -h /tmp -p 5433 -U auditor -d postgres.
Venv: /workspace/ai-workflow-automation-studio/.venv (gitignored). Ports: API 8250/UI 5350 dev; e2e 8251/5351.
GitHub: GH_CONFIG_DIR=/home/box/gh-nayges gh ... ; push with credential helper override (see task rules).

## Progress
- [x] scaffold copied from ai-enablement-platform
- [x] backend (engine, worker, AI, discovery, templates, n8n, webhooks)
- [x] tests: pytest 62 passed, 98% coverage
- [x] frontend (React Flow builder + 9 pages), lint + build clean
- [x] e2e: Playwright 7 passed; screenshots 12
- [x] docs
- [x] published https://github.com/nayges/ai-workflow-automation-studio (first CI run: gitleaks false positive on .env.example JWT_SECRET= line, allowlisted env var name)

- CI run 49147960896 green on 3c33695 (backend, frontend, e2e, secret-scan). Final status commit follows; see gh run list for its run.
