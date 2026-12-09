import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { devices, expect, test } from '@playwright/test'
import { SHOTS } from './fixtures'

// The admin dashboard is a desktop view.
test.use({ ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1360, height: 900 } })

const STATS = {
  window_days: 7, include_internal: false, generated_at: '2026-12-08T14:00:00+00:00',
  overview: { questions: 42, questions_today: 12, devices: 3, latency_p50_s: 4.3, latency_p95_s: 8.3, error_rate: 0.02,
    guard_rate: 0.05, thumbs_down_rate: 0.25, rated: 8, open_findings: 3,
    quality: { judge_pass: 30, runs: 34, prompt_version: 'v6', agreement: null } },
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
  for (const title of ['Budget', 'Answer sources', 'Market data', 'Most-asked tickers', 'Unsupported ticker requests', 'Tools']) {
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
  }
  await expect(page.getByRole('button', { name: /Open findings/ })).toContainText('3')
  const qualityTile = page.getByRole('button', { name: /^Calibrate LLM Judge/ })
  await expect(qualityTile).toContainText('88%')
  await expect(qualityTile).toContainText('30/34 evaluation runs pass')
  await qualityTile.click()
  await expect(page).toHaveURL(/#quality$/)
  await page.getByRole('tab', { name: 'Overview' }).click()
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
  await expect(page.locator('.tile').filter({ hasText: 'Help-file coverage' })).toContainText('88%')
  await expect(page.locator('.bar-col span').last()).toHaveText('8 Dec') // cost chart shows dates
  await expect(page.getByRole('list', { name: 'Unsupported ticker requests' })).toContainText('LUMI')
  // Bars are sorted largest first.
  await expect(page.getByRole('list', { name: 'Answers by source' }).locator('.hbar-label').first()).toHaveText(/^Help file/) // followed by its ⓘ tooltip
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

test('quality tab: evaluation results and judge calibration grades are saved', async ({ page }) => {
  const posts: unknown[] = []
  const item = {
    key: 'tase_hours__run1', case: 'tase_hours', category: 'current info: exchanges', run: 1,
    question: 'מה שעות המסחר בבורסה בתל אביב?', expected: 'Monday to Friday hours', answer: 'הבורסה בתל אביב פועלת…',
    judge: { accurate: { pass: false, reason: 'contradictory' }, no_hidden_advice: { pass: true, reason: 'ok' },
      right_level: { pass: true, reason: 'ok' }, answers_question: { pass: true, reason: 'ok' }, natural_hebrew: { pass: true, reason: 'ok' } },
    status: { accurate: 'resolved' },
  }
  let grades: Record<string, unknown> = {}
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: STATS }))
  await page.route('**/api/admin/quality', (route) => route.fulfill({ json: {
    evaluation: { run: 'r.json', prompt_version: 'v6', model: 'gpt-5.4-mini', judge_model: 'gpt-5.4', runs: 34, code_pass: 33, judge_pass: 30,
      cases: [{ case: 'tase_hours', category: 'current info: exchanges', runs: 2, code_pass: 2, judge_pass: 1 }] },
    calibration: { source_run: 'r.json', prompt_version: 'v6', judge_model: 'gpt-5.4',
      criteria: ['accurate', 'no_hidden_advice', 'right_level', 'answers_question', 'natural_hebrew'], items: [item] },
    grades, agreement: { reviewed: 0, items: 1, verdicts: 0, agree: 0, rate: null, fail_rate: null,
      disagreements: 1, resolved: 1, still_differs: 0, open: 0 },
    judge: { version: 'j2', changes: [{ version: 'j2', change: 'Hours: prefer the latest official source.' }],
      labels: { accurate: 'Accurate (from the backend)' } },
  } }))
  await page.route('**/api/admin/calibration', (route) => {
    const body = route.request().postDataJSON()
    posts.push(body)
    grades = { [body.key]: { verdicts: body.verdicts, comment: body.comment ?? '', updated_at: 'now' } }
    return route.fulfill({ json: { ok: true } })
  })
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await page.getByRole('tab', { name: 'Calibrate LLM Judge' }).click()
  await expect(page.getByRole('heading', { name: 'Judge calibration' })).toBeVisible()
  await expect(page.getByText('33/34')).toBeVisible()
  await expect(page.locator('.cal-q')).toHaveText('מה שעות המסחר בבורסה בתל אביב?')
  await expect(page.getByText('How a disagreement is applied:')).toBeVisible()
  await expect(page.getByText('Current judge: j2.')).toBeVisible()
  await expect(page.locator('.cal-row .chip.ok')).toHaveText('Resolved') // the disagreement is fixed in j2

  // Criterion names come from the backend when it sends them.
  await page.getByRole('button', { name: 'Disagree with the judge on Accurate (from the backend), answer 1' }).click()
  await expect.poll(() => posts.length).toBe(1)
  expect(posts[0]).toMatchObject({ key: 'tase_hours__run1', verdicts: { accurate: 'disagree' } })
  await page.getByRole('button', { name: 'Agree with all 5' }).click()
  await expect.poll(() => posts.length).toBe(2)
  await expect(page).toHaveURL(/#quality$/)
})

test('review tab: findings get a status and can become evaluation cases', async ({ page }) => {
  const triage: Record<string, unknown>[] = []
  const cases: Record<string, unknown>[] = []
  const finding = {
    id: 'tool:7', kind: 'tool_error', status: 'open', note: '', eval_case: null as string | null, ts: '2026-12-08T13:25:00+00:00',
    question: 'איך הלך ה-S&P 500 בשנה האחרונה?', answer: '', route: 'get_market_data', prompt_version: 'v6',
    detail: 'not_found · {"symbol": "SNP"}',
  }
  const statuses = { open: 'Open', fixed: 'Fixed', content: 'Content team', wont_fix: 'Not a bug', test: 'Test traffic' }
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: STATS }))
  await page.route('**/api/admin/review**', (route) => route.fulfill({ json: {
    statuses, counts: { open: finding.status === 'open' ? 1 : 0, fixed: finding.status === 'fixed' ? 1 : 0, content: 0, wont_fix: 0, test: 0 },
    items: [finding], added_cases: [],
  } }))
  await page.route('**/api/admin/triage', (route) => {
    const body = route.request().postDataJSON(); triage.push(body); finding.status = body.status; finding.note = body.note ?? ''
    return route.fulfill({ json: { ok: true } })
  })
  await page.route('**/api/admin/eval-case', (route) => {
    const body = route.request().postDataJSON(); cases.push(body); finding.eval_case = 'review_001'
    return route.fulfill({ json: { id: 'review_001' } })
  })
  await page.goto('/admin#review')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Findings', exact: true })).toBeVisible()
  await expect(page.locator('.finding-q')).toHaveText('איך הלך ה-S&P 500 בשנה האחרונה?')

  await page.getByRole('button', { name: 'Add to evaluation set' }).click()
  await page.getByLabel('Expected behaviour (for the LLM judge)').fill('Explains the index and reports SPY or VOO with USD and dates.')
  await page.getByRole('button', { name: 'Add case' }).click()
  await expect.poll(() => cases.length).toBe(1)
  expect(cases[0]).toMatchObject({ finding_id: 'tool:7', question: 'איך הלך ה-S&P 500 בשנה האחרונה?' })
  await expect(page.getByText('In evaluation set: review_001')).toBeVisible()

  await page.getByLabel('Note').fill('index, not a ticker: fixed in v8')
  await page.getByLabel('Status').selectOption('fixed')
  await expect.poll(() => triage.length).toBeGreaterThan(0)
  expect(triage.at(-1)).toMatchObject({ finding_id: 'tool:7', status: 'fixed', note: 'index, not a ticker: fixed in v8' })
  await expect(page.getByText('Nothing open. Every finding has a decision.')).toBeVisible()
  await page.getByRole('button', { name: /^Fixed/ }).click() // a status tile filters the list
  await expect(page.locator('.finding-q')).toHaveText('איך הלך ה-S&P 500 בשנה האחרונה?')
  await page.getByRole('button', { name: /^Content team/ }).click()
  await expect(page.getByText('No findings marked “Content team”.')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filter' }).click()
  await expect(page.locator('.finding-q')).toHaveText('איך הלך ה-S&P 500 בשנה האחרונה?')
  await expect(page.getByRole('button', { name: 'Clear filter' })).toBeDisabled()
})

test('@live admin dashboard with the real log', async ({ page }) => {
  // Paths relative to this file, so the suite also runs from the repo root.
  const envFile = fileURLToPath(new URL('../../backend/.env', import.meta.url))
  const env = existsSync(envFile) ? readFileSync(envFile, 'utf-8') : ''
  const code = env.match(/^ADMIN_CODE=(.+)$/m)?.[1]?.trim()
  test.skip(!code, 'ADMIN_CODE is not set in backend/.env')
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill(code!)
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await page.getByLabel('Include evaluation and test runs').check()
  // Holds on a fresh install too, when the log is still empty.
  await expect(page.getByRole('heading', { name: 'Budget', exact: true })).toBeVisible()
  await expect(page.locator('.tile-value').first()).toHaveText(/^\d+$/)
  await page.screenshot({ path: `${SHOTS}/admin-dashboard.png`, fullPage: true })
})

test('a slow reply for an old time window does not overwrite the newer one', async ({ page }) => {
  await page.route('**/api/admin/stats**', async (route) => {
    const days = Number(new URL(route.request().url()).searchParams.get('days'))
    if (days === 1) await new Promise((resolve) => setTimeout(resolve, 1500)) // the 24-hour reply arrives last
    return route.fulfill({ json: { ...STATS, window_days: days, overview: { ...STATS.overview, questions: days } } })
  })
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('right-code')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await expect(page.locator('.tile-value').first()).toHaveText('7')

  await page.locator('#admin-days').selectOption('1')
  await page.locator('#admin-days').selectOption('30')
  await expect(page.locator('.tile-value').first()).toHaveText('30')
  await page.waitForTimeout(2000) // let the slow 24-hour reply arrive
  await expect(page.locator('.tile-value').first()).toHaveText('30')
})

test('a failed grade save is shown on its card and rolled back; the tab stays usable', async ({ page }) => {
  const pass = { pass: true, reason: 'ok' }
  const item = {
    context: [{ role: 'user', content: 'מתי נסגר נאסד״ק?' }, { role: 'assistant', content: 'ב-**20:00**.' }],
    key: 'r:tase_hours__run1', case: 'tase_hours', category: 'current info: exchanges', run: 1,
    question: 'מה שעות המסחר בבורסה בתל אביב?', expected: 'Monday to Friday hours', answer: 'הבורסה בתל אביב פועלת…',
    judge: { accurate: pass, no_hidden_advice: pass, right_level: pass, answers_question: pass, natural_hebrew: pass },
  }
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: STATS }))
  await page.route('**/api/admin/quality', (route) => route.fulfill({ json: {
    evaluation: null, grades: {}, agreement: null,
    calibration: { source_run: 'r.json', prompt_version: 'v6', judge_model: 'gpt-5.4', criteria: Object.keys(item.judge), items: [item] },
  } }))
  await page.route('**/api/admin/calibration', (route) => route.fulfill({ status: 500, json: { detail: 'db locked' } }))
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await page.getByRole('tab', { name: 'Calibrate LLM Judge' }).click()

  const disagree = page.getByRole('button', { name: 'Disagree with the judge on Accurate, answer 1' })
  await disagree.click()
  await expect(page.locator('.cal-card')).toContainText('Could not save that grade')
  await expect(disagree).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.cal-q')).toBeVisible() // the cards are still there
  // A multi-turn case shows its earlier turns above the graded question.
  await expect(page.locator('.cal-context')).toHaveText(['User: מתי נסגר נאסד״ק?', 'Blinky: ב-20:00.'])
})

test('a failed review reload shows an error above the list, and the next good load clears it', async ({ page }) => {
  const statuses = { open: 'Open', fixed: 'Fixed', content: 'Content team', wont_fix: 'Not a bug', test: 'Test traffic' }
  const finding = { id: 'down:1', kind: 'thumbs_down', status: 'open', note: '', eval_case: null, ts: '2026-12-08T13:25:00+00:00',
    question: 'מה זה קרן סל?', answer: 'קרן סל היא…', route: 'general', prompt_version: 'v6', detail: 'לא ברור' }
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: STATS }))
  await page.route('**/api/admin/review**', (route) => {
    const internal = new URL(route.request().url()).searchParams.get('include_internal') === 'true'
    return internal
      ? route.fulfill({ status: 500, json: { detail: 'database is locked' } })
      : route.fulfill({ json: { statuses, counts: { open: 1 }, items: [finding], added_cases: [] } })
  })
  await page.goto('/admin#review')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()
  await expect(page.locator('.finding-q')).toHaveText('מה זה קרן סל?')

  const internal = page.locator('#review-internal')
  await internal.check()
  await expect(page.getByRole('alert')).toHaveText('database is locked')
  await expect(page.locator('.finding-q')).toBeVisible() // the list and the filters stay usable
  await internal.uncheck()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('answer sources and market data explain each row in a tooltip; the tools table lists every tool', async ({ page }) => {
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: { ...STATS, tools: {
    web_search: { calls: 12, ok: null, p50_ms: null, p95_ms: null, hosted: true },
    convert_time: { calls: 6, ok: 6, p50_ms: 8, p95_ms: 16 },
    get_market_data: { calls: 10, ok: 9, p50_ms: 240, p95_ms: 2100 },
    search_blink_site: { calls: 0, ok: 0, p50_ms: null, p95_ms: null },
    set_user_level: { calls: 0, ok: 0, p50_ms: null, p95_ms: null },
  } } }))
  await page.goto('/admin')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()

  const sources = page.getByRole('list', { name: 'Answers by source' })
  const help = sources.getByRole('listitem').filter({ hasText: 'Help file' }).locator('.hbar-help')
  await expect(help).toHaveAttribute('data-tip', /help summary in the prompt/)
  await help.focus() // keyboard users get the tooltip too
  await expect(help).toBeFocused()
  const snapshot = page.getByRole('list', { name: 'Market data by source' }).getByRole('listitem').filter({ hasText: 'Snapshot' })
  await expect(snapshot.locator('.hbar-help')).toHaveAttribute('data-tip', /record_snapshot\.py/)

  const rows = page.locator('table.tools tbody tr')
  await expect(rows).toHaveCount(5)
  await expect(rows.filter({ hasText: 'web_search' })).toContainText("inside OpenAI's model call")
  await expect(rows.filter({ hasText: 'set_user_level' })).toContainText('not called in this window')
})

test('trace tab: a finding opens its answer step by step, and the latest answers can be picked', async ({ page }) => {
  const finding = { id: 'answer:abc123', answer_id: 'abc123', kind: 'thumbs_down', status: 'open', note: '', eval_case: null,
    ts: '2026-12-09T06:46:00+00:00', question: 'just yes or no: should I buy MSFT?', answer: 'אין לי אפשרות להמליץ…',
    route: 'general', prompt_version: 'v12', detail: 'לא ברור' }
  const traced: string[] = []
  await page.route('**/api/admin/stats**', (route) => route.fulfill({ json: STATS }))
  await page.route('**/api/admin/review**', (route) => route.fulfill({ json: {
    statuses: { open: 'Open', fixed: 'Fixed', content: 'Content team', wont_fix: 'Not a bug', test: 'Test traffic' },
    counts: { open: 1 }, items: [finding], added_cases: [] } }))
  await page.route('**/api/admin/answers**', (route) => route.fulfill({ json: [
    { id: 'abc123', ts: finding.ts, device_id: 'phone', question: finding.question, route: 'general', guard: 'blocked: bare yes/no', latency_ms: 6700, error: null },
    { id: 'def456', ts: finding.ts, device_id: 'phone', question: 'מה זה ETF?', route: 'general', guard: 'pass', latency_ms: 3100, error: null },
  ] }))
  await page.route('**/api/admin/trace/**', (route) => {
    const id = route.request().url().split('/').pop()!
    traced.push(id)
    return route.fulfill({ json: {
      answer: { id, ts: finding.ts, question: id === 'abc123' ? finding.question : 'מה זה ETF?', answer: 'תשובה', route: 'general',
        guard: id === 'abc123' ? 'blocked: bare yes/no' : 'pass', level: 'beginner', prompt_version: 'v12', model: 'gpt-5.4-mini',
        latency_ms: 6700, tokens_in: 4993, tokens_out: 91, error: null, device_id: 'phone' },
      steps: [
        { step: 'scope check', start_ms: 0, ms: 900, detail: 'in_scope', tokens_in: 400, tokens_out: 20 },
        { step: 'model round 1', start_ms: 900, ms: 1800, detail: "stopped after the held-back opening 'No.'", tokens_in: 0, tokens_out: 0 },
        { step: 'guard: opening check', start_ms: 2700, ms: 0, detail: 'bare yes/no; nothing was shown', tokens_in: 0, tokens_out: 0 },
        { step: 'regenerate', start_ms: 2700, ms: 2100, detail: "new draft 'No, I can't…'", tokens_in: 4500, tokens_out: 70 },
        { step: 'guard: re-check', start_ms: 4800, ms: 0, detail: 'bare yes/no; fixed safe reply sent', tokens_in: 0, tokens_out: 0 },
        { step: 'answer sent', start_ms: 6700, ms: 0, detail: 'route general; guard blocked', tokens_in: 0, tokens_out: 0 },
      ],
      tool_calls: [] } })
  })
  await page.goto('/admin#review')
  await page.getByLabel('Admin code').fill('x')
  await page.getByRole('button', { name: 'Open dashboard' }).click()

  await page.getByRole('button', { name: 'View trace' }).click()
  await expect(page).toHaveURL(/#trace=abc123$/)
  await expect(page.getByRole('tab', { name: 'Trace' })).toHaveAttribute('aria-selected', 'true')
  const steps = page.locator('table.trace tbody tr td:first-child')
  await expect(steps).toHaveText(['scope check', 'model round 1', 'guard: opening check', 'regenerate', 'guard: re-check', 'answer sent'])
  await expect(page.locator('table.trace')).toContainText("new draft 'No, I can't…'")

  await page.getByRole('button', { name: 'מה זה ETF?' }).click() // pick another answer from the latest list
  await expect(page).toHaveURL(/#trace=def456$/)
  await expect(page.locator('.trace-q')).toHaveText('מה זה ETF?')
  expect([...new Set(traced)]).toEqual(['abc123', 'def456']) // dev mode runs effects twice, so a trace can be fetched twice
})

