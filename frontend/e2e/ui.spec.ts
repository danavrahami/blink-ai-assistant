import { expect, test } from '@playwright/test'
import { HELP_ANSWER, HOURS_ANSWER, MARKET_ANSWER, SHOTS, SNAPSHOT_ANSWER, mockApi, waitForAnswer } from './fixtures'

// UI behaviour against a mocked API: no OpenAI calls, no network, deterministic.

test.beforeEach(async ({ page }) => {
  // Start every test with an empty conversation.
  await page.addInitScript(() => {
    if (!sessionStorage.getItem('e2e-started')) {
      localStorage.clear()
      sessionStorage.setItem('e2e-started', '1')
    }
  })
})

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
  await page.route('**/api/config', (route) => route.fulfill({ json: { assistant_name: 'Blinky' } }))
  await page.route('**/api/chat', (route) => route.abort('connectionrefused'))
  await page.goto('/')
  await page.locator('.suggestion').first().click()
  await expect(page.locator('.error')).toContainText('אין חיבור לשרת')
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
