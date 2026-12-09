import { expect, test } from '@playwright/test'
import type { ServerEvent } from '../src/types'
import { HELP_ANSWER, HOURS_ANSWER, MARKET_ANSWER, SHOTS, SNAPSHOT_ANSWER, meta, mockApi, series, sse, waitForAnswer } from './fixtures'

// UI behaviour against a mocked API: no OpenAI calls, no network, deterministic.
// Each test gets a fresh browser context, so storage starts empty.

test('welcome screen is Hebrew, right-to-left, with the three example questions', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.goto('/')

  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
  await expect(page.locator('html')).toHaveAttribute('lang', 'he')
  await expect(page.getByRole('heading', { level: 1, name: 'Blinky' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2 })).toContainText('Blinky')
  await expect(page.locator('.suggestion')).toHaveCount(3)
  await expect(page.getByText('אינו ייעוץ השקעות')).toBeVisible()

  // Fits a phone screen: no horizontal scrolling.
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await page.screenshot({ path: `${SHOTS}/01-welcome.png` })
})

test('a suggested question shows the user message and the streamed answer with its source', async ({ page }) => {
  const api = await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').first().click()

  await expect(page.locator('.bubble.user')).toContainText('Market')
  await waitForAnswer(page)
  const answer = page.locator('.bubble.assistant')
  await expect(answer).toContainText('פקודת Limit')
  await expect(answer.locator('.md a')).toHaveAttribute('href', /heyblink\.com/)
  await expect(answer.locator('.md a')).toHaveAttribute('target', '_blank')
  await expect(answer.locator('.source-chip')).toHaveText(['heyblink.com'])

  expect(api.chat[0]).toMatchObject({ level: 'beginner', messages: [{ role: 'user' }] })
  await page.screenshot({ path: `${SHOTS}/02-help-answer.png`, fullPage: true })
})

test('market answer shows a comparison chart, a chart per symbol and distinct source labels', async ({ page }) => {
  await mockApi(page, [MARKET_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)

  const charts = page.locator('.chart')
  await expect(charts).toHaveCount(3)
  await expect(charts.first()).toContainText('השוואת שינוי באחוזים')
  await expect(charts.nth(1)).toContainText('Apple Inc.')
  await expect(charts.nth(2)).toContainText('458.57')
  await expect(charts.nth(2).locator('.neg')).toHaveText('-15.89%')
  await expect(page.locator('.source-chip')).toHaveText(['finance.yahoo.com · AAPL', 'finance.yahoo.com · MSFT'])
  await page.screenshot({ path: `${SHOTS}/03-market-answer.png`, fullPage: true })
})

test('recorded snapshot data is clearly labelled as not live', async ({ page }) => {
  await mockApi(page, [SNAPSHOT_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)
  // Every chart (comparison + one per symbol) carries the warning.
  await expect(page.locator('.badge-warn')).toHaveCount(3)
  await expect(page.locator('.badge-warn').first()).toContainText('נתונים שמורים')
})

test('numbers keep their sign and range order inside Hebrew text', async ({ page }) => {
  await mockApi(page, [MARKET_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)

  const isolated = page.locator('.md bdi[dir="ltr"]')
  await expect(isolated.filter({ hasText: /^-86\.61$/ })).toHaveCount(1)
  await expect(isolated.filter({ hasText: /^-15\.89%$/ })).toHaveCount(1)
  await expect(isolated.filter({ hasText: /^446\.13–548\.28$/ })).toHaveCount(1)
  // A Hebrew prefix hyphen ("ב-7") is not a minus sign.
  await expect(isolated.filter({ hasText: /^7$/ })).toHaveCount(1)
  await expect(isolated.filter({ hasText: /^-7$/ })).toHaveCount(0)
  // URLs are not touched.
  await expect(page.locator('.md a')).toHaveAttribute('href', 'https://finance.yahoo.com/quote/MSFT/')
})

test('times, time ranges and UTC offsets stay intact inside Hebrew text', async ({ page }) => {
  await mockApi(page, [HOURS_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').nth(1).click()
  await waitForAnswer(page)

  const isolated = page.locator('.md bdi[dir="ltr"]')
  for (const value of ['13:00', '20:00', '16:30–23:00', '1:00 p.m.', 'UTC-05:00']) {
    await expect(isolated.filter({ hasText: new RegExp(`^${value.replace(/[.]/g, '\\.')}$`) })).toHaveCount(1)
  }
  // The visible text reads in the right order.
  await expect(page.locator('.md')).toContainText('20:00 שעון ישראל')
  await page.screenshot({ path: `${SHOTS}/06-hours-answer.png` })
})

test('thumbs down asks for a reason and sends it with the answer id', async ({ page }) => {
  const api = await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)

  await page.getByRole('button', { name: 'תשובה לא טובה' }).click()
  await expect(page.getByText('מה לא היה טוב?')).toBeVisible()
  await page.screenshot({ path: `${SHOTS}/04-feedback-reasons.png` })
  await page.getByRole('button', { name: 'לא ברור' }).click()

  await expect(page.getByText('תודה על המשוב!')).toBeVisible()
  expect(api.feedback).toEqual([{ answer_id: 'test-answer-1', rating: 'down', reason: 'לא ברור' }])
})

test('"simpler" and "more detail" re-ask at a different level', async ({ page }) => {
  const api = await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)

  await page.getByRole('button', { name: 'יותר פרטים' }).click()
  await expect(page.locator('.bubble.assistant')).toHaveCount(2)
  await waitForAnswer(page)
  expect(api.chat[1]).toMatchObject({ level: 'intermediate' })
  const messages = api.chat[1].messages as { role: string; content: string }[]
  expect(messages.at(-1)).toEqual({ role: 'user', content: 'אפשר יותר פרטים?' })
  expect(messages.length).toBe(3) // question, first answer, follow-up

  await page.getByRole('button', { name: 'הסבר פשוט יותר' }).click()
  await expect(page.locator('.bubble.assistant')).toHaveCount(3)
  await waitForAnswer(page)
  expect(api.chat[2]).toMatchObject({ level: 'beginner' })
})

test('developer mode shows the answer source; it is hidden by default', async ({ page }) => {
  await mockApi(page, [MARKET_ANSWER])
  await page.goto('/?dev=1')
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)
  await expect(page.locator('.dev-info')).toContainText('נתוני שוק (Yahoo)')
  await expect(page.locator('.dev-info')).toContainText('guard: pass')
  await page.screenshot({ path: `${SHOTS}/05-dev-mode.png`, fullPage: true })

  await page.goto('/?dev=0')
  await expect(page.locator('.bubble.assistant')).toHaveCount(1) // conversation kept after reload
  await expect(page.locator('.dev-info')).toHaveCount(0)
})

test('the header switch turns developer mode on and off and remembers it', async ({ page }) => {
  await mockApi(page, [MARKET_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)
  const devSwitch = page.getByRole('switch', { name: 'Developer mode' })
  await expect(devSwitch).toHaveAttribute('aria-checked', 'false')
  await expect(page.locator('.dev-info')).toHaveCount(0)

  await devSwitch.click()
  await expect(devSwitch).toHaveAttribute('aria-checked', 'true')
  await expect(page.locator('.dev-info')).toContainText('guard: pass')

  await page.reload() // an installed app has no address bar, so the switch state must persist
  await expect(page.locator('.dev-info')).toHaveCount(1)
  await page.getByRole('switch', { name: 'Developer mode' }).click()
  await expect(page.locator('.dev-info')).toHaveCount(0)
})

test('conversation survives a reload; "new chat" clears it', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)

  await page.reload()
  await expect(page.locator('.bubble.user')).toHaveCount(1)
  await page.getByRole('button', { name: 'שיחה חדשה', exact: true }).click()
  await expect(page.locator('.suggestion')).toHaveCount(3)
})

test('typing a question and pressing Enter sends it; Shift+Enter adds a line', async ({ page }) => {
  const api = await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  const box = page.getByLabel('שאלה')
  await box.fill('שורה ראשונה')
  await box.press('Shift+Enter')
  await box.pressSequentially('שורה שנייה')
  await box.press('Enter')
  await waitForAnswer(page)
  expect((api.chat[0].messages as { content: string }[])[0].content).toBe('שורה ראשונה\nשורה שנייה')
})

test('a server error shows a clear message instead of an answer', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER]) // then override /api/chat below; the latest route wins
  await page.route('**/api/chat', (route) => route.abort('connectionrefused'))
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await expect(page.locator('.error')).toContainText('אין חיבור לשרת')
})

test('new chat cancels an answer that stalled, without an error', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER]) // then override /api/chat below; the latest route wins
  await page.route('**/api/chat', () => {}) // the server never answers
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await expect(page.locator('.bubble.assistant')).toHaveCount(1)
  await page.getByRole('button', { name: 'שיחה חדשה', exact: true }).click()
  await expect(page.locator('.bubble')).toHaveCount(0)
  await expect(page.locator('.error')).toHaveCount(0)
  await page.locator('textarea').fill('מה זה ETF?')
  await expect(page.getByRole('button', { name: 'שליחה' })).toBeEnabled()
})

test('a stream with no events for 60 seconds ends with a connection error', async ({ page }) => {
  await page.clock.install()
  await mockApi(page, [HELP_ANSWER]) // then override /api/chat below; the latest route wins
  await page.route('**/api/chat', () => {}) // the server never answers
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await expect(page.locator('.bubble.assistant')).toHaveCount(1)
  await page.clock.runFor(61_000)
  await expect(page.locator('.error')).toContainText('אין חיבור לשרת')
  await page.locator('textarea').fill('מה זה ETF?')
  await expect(page.getByRole('button', { name: 'שליחה' })).toBeEnabled()
})

test('the header icon refreshes the chat and spins once', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)

  const icon = page.getByRole('button', { name: 'רענון: שיחה חדשה' })
  await icon.click()
  await expect(icon.locator('img')).toHaveClass(/spin/)
  await expect(page.locator('.suggestion')).toHaveCount(3) // back to a fresh chat
  await expect(icon.locator('img')).not.toHaveClass(/spin/) // the spin ends on its own
})

test('question bubbles cycle through the card colors and keep them after reload', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.goto('/')
  const box = page.getByLabel('שאלה')
  for (const q of ['שאלה ראשונה', 'שאלה שנייה', 'שאלה שלישית']) {
    await box.fill(q)
    await box.press('Enter')
    await waitForAnswer(page)
  }
  const tones = await page.locator('.bubble.user').evaluateAll((els) =>
    els.map((el) => [...el.classList].find((c) => c.startsWith('tone-'))))
  expect(tones).toEqual(['tone-pink', 'tone-green', 'tone-purple'])

  await page.reload()
  const after = await page.locator('.bubble.user').evaluateAll((els) =>
    els.map((el) => [...el.classList].find((c) => c.startsWith('tone-'))))
  expect(after).toEqual(tones)
  await page.screenshot({ path: `${SHOTS}/07-colored-questions.png` })
})

test('a long saved conversation sends only its last 20 messages', async ({ page }) => {
  const api = await mockApi(page, [HELP_ANSWER])
  await page.addInitScript(() => {
    if (sessionStorage.getItem('seeded')) return
    sessionStorage.setItem('seeded', '1')
    const messages = Array.from({ length: 60 }, (_, i) => ({
      id: `m${i}`, role: i % 2 ? 'assistant' : 'user', content: `הודעה ${i}`, tone: 'pink',
    }))
    localStorage.setItem('blinky.v1', JSON.stringify({ messages, level: 'beginner', deviceId: 'test', dev: false }))
  })
  await page.goto('/')
  await page.locator('textarea').fill('שאלה חדשה')
  await page.getByRole('button', { name: 'שליחה' }).click()
  await waitForAnswer(page)
  const sent = api.chat[0].messages as { content: string }[]
  expect(sent).toHaveLength(20)
  expect(sent.at(-1)!.content).toBe('שאלה חדשה')
  // The browser keeps only the last 40 messages, ending with the new question and its answer.
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('blinky.v1')!).messages as { content: string }[])
  expect(saved).toHaveLength(40)
  expect(saved.at(-2)!.content).toBe('שאלה חדשה')
})

test('when browser storage is full, the newest messages are still saved', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.addInitScript(() => {
    const setItem = Storage.prototype.setItem
    Storage.prototype.setItem = function (key: string, value: string) {
      if (value.length > 4000) throw new DOMException('quota exceeded', 'QuotaExceededError') // a tiny quota
      setItem.call(this, key, value)
    }
    if (sessionStorage.getItem('seeded')) return
    sessionStorage.setItem('seeded', '1')
    const messages = Array.from({ length: 60 }, (_, i) => ({
      id: `m${i}`, role: i % 2 ? 'assistant' : 'user', content: `הודעה ${i} ${'מילים '.repeat(20)}`, tone: 'pink',
    }))
    setItem.call(localStorage, 'blinky.v1', JSON.stringify({ messages, level: 'beginner', deviceId: 'test', dev: false }))
  })
  await page.goto('/')
  await page.locator('textarea').fill('שאלה חדשה')
  await page.getByRole('button', { name: 'שליחה' }).click()
  await waitForAnswer(page)
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem('blinky.v1')!).messages as { content: string }[])
  expect(saved).toHaveLength(10)
  expect(saved.at(-2)!.content).toBe('שאלה חדשה')
})

test('a server error status shows a server message, not "no connection"', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER]) // then override /api/chat below; the latest route wins
  await page.route('**/api/chat', (route) => route.fulfill({ status: 422, json: { detail: 'too many messages' } }))
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await expect(page.locator('.error')).toContainText('השרת לא הצליח לענות')
})

test('Hebrew prefix hyphens and a comma after a number stay outside the number', async ({ page }) => {
  await mockApi(page, [[
    { type: 'text', delta: 'עלייה של כ-3% ב-24 בדצמבר 2026, המסחר נסגר מוקדם.' }, meta('general'), { type: 'done' },
  ]])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  await expect(page.locator('.md bdi')).toHaveText(['3%', '24', '2026'])
})

test('server events split across network reads are put back together', async ({ page }) => {
  // Real streamChat against a body delivered in 5-byte pieces: events and Hebrew characters are cut mid-way.
  await mockApi(page, [HELP_ANSWER]) // /api/chat itself is answered by the fetch stub below
  await page.addInitScript((body) => {
    const realFetch = window.fetch
    window.fetch = async (input, init) => {
      if (!String(input).includes('/api/chat')) return realFetch(input, init)
      const bytes = new TextEncoder().encode(body)
      let at = 0
      const stream = new ReadableStream({
        pull(controller) {
          if (at >= bytes.length) return controller.close()
          controller.enqueue(bytes.slice(at, at + 5))
          at += 5
        },
      })
      return new Response(stream, { status: 200, headers: { 'content-type': 'text/event-stream' } })
    }
  }, sse(HELP_ANSWER))
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  await expect(page.locator('.bubble.assistant .md')).toContainText('פקודת Market מתבצעת במחיר הזמין בשוק')
  await expect(page.locator('.source-chip')).toHaveText(['heyblink.com'])
})

test('feedback that fails to save shows an error and can be sent again', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  let attempts = 0
  await page.route('**/api/feedback', (route) =>
    ++attempts === 1 ? route.fulfill({ status: 404, json: { detail: 'Answer not found.' } }) : route.fulfill({ json: { ok: true } }))
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  await page.getByRole('button', { name: 'תשובה טובה' }).click()
  await expect(page.getByRole('alert')).toContainText('לא הצלחנו לשמור את המשוב')
  await expect(page.locator('.feedback-done')).toHaveCount(0)
  await page.getByRole('button', { name: 'תשובה טובה' }).click()
  await expect(page.locator('.feedback-done')).toHaveText('תודה על המשוב!')
})

test('a source URL with a malformed escape is shown as is instead of crashing the app', async ({ page }) => {
  await mockApi(page, [[
    { type: 'text', delta: 'מבצעים בחנויות.' },
    { type: 'sources', items: [{ url: 'https://example.com/deals/50%-off', title: null },
      { url: 'https://example.com/deals/%zz', title: null }] },
    meta('web_search'), { type: 'done' },
  ]])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  await expect(page.locator('.source-chip')).toHaveText(['example.com · 50%-off', 'example.com · %zz'])
})

test('two charts of the same ticker get their own gradient', async ({ page }) => {
  const answer = (closes: number[]): ServerEvent[] => [
    { type: 'market', data: series('AAPL', 'Apple Inc.', closes) }, { type: 'text', delta: 'Apple Inc. (AAPL).' },
    meta('market_data'), { type: 'done' },
  ]
  await mockApi(page, [answer([100, 110]), answer([110, 100])])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  await page.locator('textarea').fill('ושוב AAPL?')
  await page.getByRole('button', { name: 'שליחה' }).click()
  await expect(page.locator('.bubble.assistant')).toHaveCount(2)
  await waitForAnswer(page)
  const ids = await page.locator('linearGradient').evaluateAll((els) => els.map((e) => e.id))
  expect(ids).toHaveLength(2)
  expect(new Set(ids).size).toBe(2)
})

test('a streaming answer stops pulling the view down once the reader scrolls up', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER]) // /api/chat itself is answered by the fetch stub below
  const paragraphs = Array.from({ length: 12 }, (_, i) => `פסקה ${i + 1}: ${'הסבר ארוך על קרנות סל ופיזור. '.repeat(6)}\n\n`)
  await page.addInitScript((deltas) => {
    const realFetch = window.fetch
    window.fetch = async (input, init) => {
      if (!String(input).includes('/api/chat')) return realFetch(input, init)
      const encoder = new TextEncoder()
      let i = 0
      const stream = new ReadableStream({
        async pull(controller) {
          await new Promise((resolve) => setTimeout(resolve, 250)) // one paragraph every 250 ms
          if (i < deltas.length) controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: 'text', delta: deltas[i++] })}\n\n`))
          else controller.close()
        },
      })
      return new Response(stream, { status: 200, headers: { 'content-type': 'text/event-stream' } })
    }
  }, paragraphs)
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  const list = page.locator('.messages')
  const shown = () => page.locator('.bubble.assistant .md p').count()
  await expect.poll(shown).toBeGreaterThanOrEqual(4) // the answer has grown past the screen
  const atBottom = () => list.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight < 80)
  expect(await atBottom()).toBe(true) // followed so far

  await list.evaluate((el) => el.scrollTo({ top: 0 })) // the reader scrolls up to reread
  const before = await shown()
  await expect.poll(shown).toBeGreaterThanOrEqual(before + 3)
  expect(await list.evaluate((el) => el.scrollTop)).toBe(0) // not pulled down while more text arrived
})

test('the comparison chart places each series by date, so a missing day does not stretch a line', async ({ page }) => {
  const msft = { ...series('MSFT', 'Microsoft Corporation', [500, 490, 480]), points: [['2026-11-10', 500], ['2026-11-11', 490], ['2026-11-12', 480]] as [string, number][] }
  await mockApi(page, [[
    { type: 'market', data: series('AAPL', 'Apple Inc.', [100, 101, 102, 103]) }, // 10–13 Nov
    { type: 'market', data: msft }, // 10–12 Nov: no data for the 13th
    { type: 'text', delta: 'השוואה.' }, meta('market_data'), { type: 'done' },
  ]])
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  const lastX = (d: string) => Number(d.trim().split(/[ML]/).at(-1)!.split(',')[0])
  const [aapl, msftPath] = await page.locator('.chart').first().locator('path').evaluateAll((els) => els.map((e) => e.getAttribute('d')!))
  expect(lastX(msftPath)).toBeLessThan(lastX(aapl)) // MSFT ends on the 12th, one step before AAPL
})

test('in developer mode each answer links to its trace on the admin dashboard', async ({ page }) => {
  await mockApi(page, [HELP_ANSWER])
  await page.goto('/?dev=1')
  await page.locator('.suggestion').first().click()
  await waitForAnswer(page)
  const link = page.locator('.dev-info a', { hasText: 'trace' })
  await expect(link).toHaveAttribute('href', '/admin#trace=test-answer-1')
  await expect(link).toHaveAttribute('target', '_blank')
})

