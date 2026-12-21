import { readFileSync } from 'node:fs'
import { expect, test, type Page } from '@playwright/test'

const signIn = async (page: Page, persona: string) => {
  await page.goto('/')
  await page.getByTestId(`persona-${persona}`).click()
  await expect(page.getByTestId('kpis')).toBeVisible()
}

test('demo login shows the ROI dashboard with charts', async ({ page }) => {
  await signIn(page, 'veridian-admin')
  await expect(page.getByTestId('org-name')).toHaveText('Veridian Fintech')
  await expect(page.getByTestId('chart-runs').locator('.recharts-bar-rectangle').first()).toBeVisible()
  await expect(page.getByTestId('wf-value')).toContainText('Lead routing')
})

test('builder: add a step from the palette, connect it, save and validate', async ({ page }) => {
  await signIn(page, 'harborline-builder')
  await page.getByTestId('nav-workflows').click()
  await page.getByTestId('new-name').fill('E2E notify flow')
  await page.getByTestId('create-workflow').click()
  await expect(page.getByTestId('canvas')).toBeVisible()
  await page.getByTestId('palette-notify').click()
  await expect(page.getByTestId('node-Notify 1')).toBeVisible()
  const src = page.getByTestId('handle-Manual trigger-out')
  const dst = page.getByTestId('node-Notify 1').locator('.react-flow__handle-left')
  const a = (await src.boundingBox())!, b = (await dst.boundingBox())!
  await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2)
  await page.mouse.down()
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 12 })
  await page.mouse.up()
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)
  await page.getByTestId('validate').click()
  await expect(page.getByTestId('builder-msg')).toContainText('valid')
  await page.getByTestId('save').click()
  await expect(page.getByTestId('builder-msg')).toContainText('version 2')
  await page.getByTestId('run-now').click()
  await expect(page.getByTestId('run-status')).toHaveText('succeeded', { timeout: 20_000 })
  await expect(page.getByTestId('timeline')).toContainText('notification logged to outbox (not sent)')
})

test('template run pauses for approval, approver approves, run completes', async ({ page }) => {
  await signIn(page, 'harborline-builder')
  await page.getByTestId('nav-templates').click()
  await page.getByTestId('use-invoice-intake').click()
  await page.getByTestId('run-input').fill('{"text": "Invoice INV-7781 total $7,450.00 due 2026-12-30 from ap@vendor.example"}')
  await page.getByTestId('run-now').click()
  await expect(page.getByTestId('run-status')).toHaveText('waiting approval', { timeout: 20_000 })
  await expect(page.getByTestId('timeline')).toContainText('a***@vendor.example')
  const runUrl = page.url()
  await page.getByTestId('sign-out').click()
  await signIn(page, 'harborline-approver')
  await page.getByTestId('nav-approvals').click()
  const card = page.getByTestId('approval-list').locator(':scope > div', { hasText: 'INV-7781' })
  await card.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByTestId('approval-list').locator(':scope > div', { hasText: 'INV-7781' })).toHaveCount(0)
  await page.goto(runUrl)
  await expect(page.getByTestId('run-status')).toHaveText('succeeded', { timeout: 20_000 })
})

test('dead letter replay from the failed step', async ({ page }) => {
  await signIn(page, 'pinecrest-builder')
  await page.getByTestId('nav-dead-letters').click()
  await expect(page.getByTestId('dlq-table')).toContainText('Legacy ERP vendor sync')
  await page.locator('[data-testid^="dl-replay-"]').first().click()
  await expect(page.getByTestId('run-status')).toHaveText('failed', { timeout: 20_000 })
  await expect(page.getByTestId('step-fetch')).toContainText('reused')
})

test('process discovery: analysis and draft workflow', async ({ page }) => {
  await signIn(page, 'veridian-builder')
  await page.getByTestId('nav-discovery').click()
  await expect(page.getByTestId('cases')).toHaveText('240')
  await expect(page.getByTestId('candidates')).toContainText('Approve loan')
  await page.getByTestId('draft-1').click()
  await expect(page.getByTestId('wf-status')).toHaveText('draft')
  await expect(page.getByTestId('canvas')).toContainText('Verify identity')
})

test('viewer is read-only and audit is admin-only', async ({ page }) => {
  await signIn(page, 'harborline-viewer')
  await page.getByTestId('nav-workflows').click()
  await expect(page.getByTestId('create-workflow')).toHaveCount(0)
  await page.getByTestId('wf-Invoice intake').click()
  await expect(page.getByText('Read-only: your role cannot edit workflows.')).toBeVisible()
  await page.getByTestId('nav-audit').click()
  await expect(page.getByText('The audit log is visible to admins only.')).toBeVisible()
})

test('dark mode and mobile navigation', async ({ page }) => {
  await signIn(page, 'harborline-admin')
  await page.getByTestId('theme-toggle').click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByTestId('menu-button').click()
  await page.getByRole('dialog').getByTestId('nav-runs').click()
  await expect(page.getByTestId('runs-table')).toBeVisible()
})

test('run history exports agent execution traces as JSON and CSV, honouring the status filter', async ({ page }) => {
  await signIn(page, 'harborline-builder')
  await page.getByTestId('nav-runs').click()
  await expect(page.getByTestId('runs-table')).toBeVisible()

  const jsonDownload = page.waitForEvent('download')
  await page.getByTestId('export-traces-json').click()
  const json = await jsonDownload
  expect(json.suggestedFilename()).toBe('agent-execution-traces.json')
  const doc = JSON.parse(readFileSync(await json.path(), 'utf8'))
  expect(doc.runs.length).toBeGreaterThan(0)
  expect(doc.summary.runs).toBe(doc.runs.length)
  expect(doc.summary.ai_steps).toBeGreaterThan(0)
  expect(doc.runs.some((r: { trace: unknown[] }) => r.trace.length > 0)).toBe(true)

  await page.getByTestId('status-filter').selectOption('failed')
  const csvDownload = page.waitForEvent('download')
  await page.getByTestId('export-traces-csv').click()
  const csv = await csvDownload
  expect(csv.suggestedFilename()).toBe('agent-execution-traces.csv')
  const lines = readFileSync(await csv.path(), 'utf8').trim().split('\n')
  expect(lines[0]).toContain('run_id,workflow_id,workflow_name,run_status')
  expect(lines.length).toBeGreaterThan(1)
  for (const line of lines.slice(1)) expect(line.split(',')[3]).toBe('failed')
  await expect(page.getByTestId('export-traces-status')).toContainText('status: failed')
})
