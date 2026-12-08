import { readFileSync } from 'node:fs'
import { devices, expect, test } from '@playwright/test'
import { SHOTS } from './fixtures'

// The admin dashboard is a desktop view.
test.use({ ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1360, height: 900 } })

const STATS = {
  window_days: 7, include_internal: false, generated_at: '2026-12-08T14:00:00+00:00',
  overview: { questions: 42, questions_today: 12, devices: 3, latency_p50_s: 4.3, latency_p95_s: 8.3, error_rate: 0.02,
    guard_rate: 0.05, thumbs_down_rate: 0.25, rated: 8 },
  budget: { budget_usd: 15, spent_usd: 3.1, since: '2026-12-08T11:00:00+00:00', per_day_usd: 0.9,
    projected_runout: '2026-12-21', rates: { input_per_m: 0.75, output_per_m: 4.5, per_search: 0.01 } },
  daily: ['2026-12-02', '2026-12-03', '2026-12-04', '2026-12-05', '2026-12-06', '2026-12-07', '2026-12-08'].map((date, i) => ({
    date, questions: i * 2, cost: i * 0.1, routes: { help_file: i, web_search: i },
  })),
  routes: { help_file: 14, web_search: 12, market_data: 10, general: 4, support_fallback: 1, error: 1 },
  help_coverage: 0.875,
  help_gaps: [{ question: 'איך מחליפים את מספר הטלפון בחשבון בבלינק?', count: 2 }],
  tools: { get_market_data: { calls: 10, ok: 9, p50_ms: 240, p95_ms: 2100 }, convert_time: { calls: 6, ok: 6, p50_ms: 8, p95_ms: 16 } },
  market: { modes: { live: 6, cache: 2, snapshot: 1, failed: 1 }, cache_hit_ratio: 0.25,
    top_tickers: [{ symbol: 'AAPL', count: 5 }], unsupported: [{ symbol: 'LUMI', count: 1 }] },
  guard_events: [['regenerated: bare yes/no', 1]],
  errors: [],
  tool_errors: [{ ts: '2026-12-08T12:00:00+00:00', tool: 'get_market_data', args: '{"symbol": "LUMI"}', error: 'not_found' }],
  feedback: { up: 6, down: 2, reasons: { 'לא ברור': 2 }, queue: [{
    id: 'a1', ts: '2026-12-08T12:30:00+00:00', question: 'מה זה קרן סל?', answer: 'קרן סל היא…', route: 'general', guard: 'pass',
    error: null, level: 'beginner', prompt_version: 'v7', feedback_reason: 'לא ברור', feedback_comment: null,
  }] },
}

test('asks for the admin code, rejects a wrong one, then shows every section', async ({ page }) => {
  let refreshes = 0
  await page.route('**/api/admin/stats**', (route) => {
    refreshes++
    const ok = route.request().headers()['x-admin-code'] === 'right-code'
    return ok ? route.fulfill({ json: STATS }) : route.fulfill({ status: 401, json: { detail: 'Wrong admin code.' } })
  })
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('wrong')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await expect(page.getByText('Wrong admin code.')).toBeVisible()

  await page.getByLabel('Admin code').fill('right-code')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  for (const title of ['Budget', 'Answer sources', 'Market data', 'Tools', 'Help-file gaps', 'Recent errors']) {
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
  }
  await expect(page.getByRole('heading', { name: /review queue/ })).toBeVisible()
  const openBlinky = page.getByRole('link', { name: 'Open Blinky' })
  await expect(openBlinky).toHaveAttribute('target', '_blank')
  // The header icon and the Refresh button both reload the data and spin the icon.
  const before = refreshes
  await page.getByRole('button', { name: 'Refresh', exact: true }).click()
  await expect(page.locator('.avatar-btn img')).toHaveClass(/spin/)
  await expect.poll(() => refreshes).toBeGreaterThan(before)
  const afterButton = refreshes
  await page.getByRole('button', { name: 'Refresh dashboard (Blinky icon)' }).click()
  await expect.poll(() => refreshes).toBeGreaterThan(afterButton)
  await expect(page.locator('.tile-value').first()).toHaveText('42')
  await expect(page.getByText('88%')).toBeVisible() // help-file coverage
  await expect(page.locator('.bar-col span').last()).toHaveText('8 Dec') // cost chart shows dates
  await expect(page.getByRole('list', { name: 'Unsupported ticker requests' })).toContainText('LUMI')
  // Bars are sorted largest first.
  await expect(page.getByRole('list', { name: 'Answers by source' }).locator('.hbar-label').first()).toHaveText('Help file')
  await expect(page.getByText('מה זה קרן סל?')).toBeVisible()
})

test('the include-test-runs toggle and window are sent to the API', async ({ page }) => {
  const urls: string[] = []
  await page.route('**/api/admin/stats**', (route) => { urls.push(route.request().url()); return route.fulfill({ json: STATS }) })
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await page.getByLabel('Include evaluation and test runs').check()
  await page.getByLabel('Window').selectOption('30')
  await expect.poll(() => urls.at(-1)).toContain('days=30')
  expect(urls.at(-1)).toContain('include_internal=true')
})

test('@live admin dashboard with the real log', async ({ page }) => {
  const env = readFileSync('../backend/.env', 'utf-8')
  const code = env.match(/^ADMIN_CODE=(.+)$/m)?.[1]?.trim()
  test.skip(!code, 'ADMIN_CODE is not set in backend/.env')
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill(code!)
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await page.getByLabel('Include evaluation and test runs').check()
  await expect(page.locator('.tile-value').first()).not.toHaveText('0')
  await page.screenshot({ path: `${SHOTS}/admin-dashboard.png`, fullPage: true })
})
