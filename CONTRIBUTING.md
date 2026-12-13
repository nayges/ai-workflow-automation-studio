# Contributing

1. Run the backend tests against PostgreSQL with `python -m pytest --cov=backend/app`. Set `TEST_DATABASE_URL` to a throwaway database, because the suite drops its schema.
2. Run `npm run lint && npm run build` in `frontend/`, then `npx playwright test wfstudio.spec.ts` in `tests/e2e/`.
3. Change the schema only through a new Alembic migration.
4. Never commit secrets or real personal or business data. Demo data must stay synthetic.
