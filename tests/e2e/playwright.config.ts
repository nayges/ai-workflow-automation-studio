import { defineConfig, devices } from '@playwright/test'

// Starts the FastAPI backend (demo mode, freshly reset + seeded database) and the Vite dev server unless E2E_BASE_URL
// is set. reset-demo refuses outside demo mode and unless the typed database name matches. Ports: API 8251, UI 5351.
const PY = process.env.PYTHON ?? 'python'
const BASE_URL = process.env.E2E_BASE_URL ?? 'http://localhost:5351'
const DATABASE_URL = process.env.DATABASE_URL ?? 'postgresql+psycopg://wfstudio:wfstudio_local_dev@localhost:5433/wfstudio_e2e'
const DB_NAME = new URL(DATABASE_URL.replace(/^postgresql\+psycopg/, 'postgresql')).pathname.slice(1)

export default defineConfig({
  testDir: '.',
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: { baseURL: BASE_URL, trace: 'retain-on-failure', viewport: { width: 1440, height: 1000 } },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } }],
  webServer: process.env.E2E_BASE_URL ? undefined : [
    {
      command: `${PY} -m app.cli migrate && ${PY} -m app.cli reset-demo --confirm-database ${DB_NAME} && ${PY} -m uvicorn app.main:app --host 127.0.0.1 --port 8251`,
      cwd: '../../backend',
      env: { DATABASE_URL, APP_MODE: 'demo', RATE_LIMIT_PER_MINUTE: '5000', LOGIN_RATE_LIMIT_PER_MINUTE: '1000', CORS_ORIGINS: 'http://localhost:5351', RETRY_BACKOFF_SCALE: '0.05', DELAY_SCALE: '0.2', SCHEDULER_ENABLED: 'false' },
      url: 'http://127.0.0.1:8251/api/health',
      reuseExistingServer: false,
      timeout: 90_000,
    },
    {
      command: 'npm run dev -- --port 5351 --strictPort',
      cwd: '../../frontend',
      env: { API_PROXY_TARGET: 'http://127.0.0.1:8251' },
      url: 'http://localhost:5351',
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
