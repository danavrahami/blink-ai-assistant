import { fileURLToPath } from 'node:url'
import type { Page, Route } from '@playwright/test'
import type { MarketSeries, ServerEvent } from '../src/types'

// Typed as the app's own events, so a renamed field breaks the mocks at compile time, not silently.
type Event = ServerEvent
type Meta = Extract<ServerEvent, { type: 'meta' }>

// Relative to this file, so screenshots land in e2e/screenshots from any working directory.
export const SHOTS = fileURLToPath(new URL('./screenshots', import.meta.url))

export function sse(events: Event[]): string {
  return events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join('')
}

export function meta(route: string, extra: Partial<Meta> = {}): Meta {
  return {
    type: 'meta', answer_id: 'test-answer-1', route, level: 'beginner', model: 'gpt-5.4-mini',
    prompt_version: 'v1', tools: [], guard: 'pass', tokens: { in: 8000, out: 200 }, searches: 0,
    latency_ms: 2100, ...extra,
  }
}

export function series(symbol: string, name: string, closes: number[]): MarketSeries {
  return {
    symbol, name, currency: 'USD', period: '1mo', data_mode: 'live',
    points: closes.map((c, i) => [`2026-11-${String(10 + i).padStart(2, '0')}`, c]),
  }
}

/** A market-data answer for AAPL and MSFT, as the backend streams it. */
export const MARKET_ANSWER: Event[] = [
  { type: 'status', text: 'שולף נתוני שוק…' },
  { type: 'market', data: series('AAPL', 'Apple Inc.', [350.69, 352.1, 347.3, 349.46]) },
  { type: 'market', data: series('MSFT', 'Microsoft Corporation', [545.18, 520.4, 470.2, 458.57]) },
  { type: 'text', delta: '**Microsoft Corporation (MSFT)** ' },
  { type: 'text', delta: 'נסגרה ב-7 בדצמבר 2026 על **458.57 דולר (USD)**, שינוי של **-86.61 דולר** (**-15.89%**).\n\n' },
  { type: 'text', delta: 'טווח בחודש: **446.13–548.28 דולר**. [Yahoo Finance](https://finance.yahoo.com/quote/MSFT/)' },
  { type: 'sources', items: [
    { url: 'https://finance.yahoo.com/quote/AAPL/', title: 'Yahoo Finance – AAPL' },
    { url: 'https://finance.yahoo.com/quote/MSFT/', title: 'Yahoo Finance – MSFT' },
  ] },
  meta('market_data', { tools: ['get_market_data', 'get_market_data'] }),
  { type: 'done' },
]

export const HELP_ANSWER: Event[] = [
  { type: 'text', delta: 'פקודת **Market** מתבצעת במחיר הזמין בשוק. פקודת **Limit** מתבצעת רק במחיר שקבעתם או טוב ממנו.\n\n' },
  { type: 'text', delta: 'מקור: [Blink – השקעות ומסחר](https://heyblink.com/support-category/investments/)' },
  { type: 'sources', items: [{ url: 'https://heyblink.com/support-category/investments/', title: null }] },
  meta('help_file'),
  { type: 'done' },
]

/** The same market answer when Yahoo is down and the recorded snapshot is used. */
export const SNAPSHOT_ANSWER: Event[] = MARKET_ANSWER.map((e) =>
  e.type === 'market' ? { ...e, data: { ...e.data, data_mode: 'snapshot' } } : e,
)

export const HOURS_ANSWER: Event[] = [
  { type: 'text', delta: 'ב-24 בדצמבר 2026 המסחר נסגר ב-**13:00 שעון ניו יורק** (**20:00 שעון ישראל**), ' },
  { type: 'text', delta: 'במקום 16:30–23:00 כרגיל. בנוסח המקורי: 1:00 p.m., כלומר UTC-05:00.' },
  meta('web_search'),
  { type: 'done' },
]

export interface Captured {
  chat: Record<string, unknown>[]
  feedback: Record<string, unknown>[]
}

/** Mock the API. Each chat request gets the next answer from the list (the last one repeats). */
export async function mockApi(page: Page, answers: Event[][]): Promise<Captured> {
  const captured: Captured = { chat: [], feedback: [] }
  await page.route('**/api/config', (route) => route.fulfill({ json: { assistant_name: 'Blinky' } }))
  await page.route('**/api/chat', (route: Route) => {
    captured.chat.push(route.request().postDataJSON())
    const events = answers[Math.min(captured.chat.length - 1, answers.length - 1)]
    return route.fulfill({ status: 200, headers: { 'content-type': 'text/event-stream' }, body: sse(events) })
  })
  await page.route('**/api/feedback', (route) => {
    captured.feedback.push(route.request().postDataJSON())
    return route.fulfill({ json: { ok: true } })
  })
  return captured
}

/** Wait until the latest answer has finished (its feedback buttons appear). */
export async function waitForAnswer(page: Page): Promise<void> {
  await page.locator('.bubble.assistant').last().locator('.answer-actions').waitFor()
}
