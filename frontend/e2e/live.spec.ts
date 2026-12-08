import { expect, test } from '@playwright/test'
import { SHOTS, waitForAnswer } from './fixtures'

// The three example questions from the brief, against the real backend and model.
// Run with: npm run test:e2e:live   (needs backend/.env with OPENAI_API_KEY; costs a few cents)

test.describe.configure({ mode: 'serial' })

// A fresh chat on the internal 'e2e' device, so the dashboard hides this traffic by default.
test.beforeEach(async ({ page }) => {
  await page.goto('/?dev=1')
  await page.evaluate(() => {
    localStorage.clear()
    localStorage.setItem('blinky.v1', JSON.stringify({ messages: [], level: 'beginner', deviceId: 'e2e', dev: true }))
  })
  await page.goto('/?dev=1')
})

test('@live Market vs Limit is answered from Blink help content with its source', async ({ page }) => {
  await page.locator('.suggestion').nth(0).click()
  await waitForAnswer(page)
  const answer = page.locator('.bubble.assistant')
  await expect(answer).toContainText('Market')
  await expect(answer).toContainText('Limit')
  await expect(answer.locator('.source-chip').first()).toContainText('heyblink.com')
  await expect(answer.locator('.dev-info')).toContainText('קובץ העזרה')
  await page.screenshot({ path: `${SHOTS}/live-1-market-vs-limit.png`, fullPage: true })
})

test('@live Nasdaq close on 24 Dec 2026 comes from web search: 20:00 Israel time', async ({ page }) => {
  await page.locator('.suggestion').nth(1).click()
  await waitForAnswer(page)
  const answer = page.locator('.bubble.assistant')
  await expect(answer).toContainText('20:00')
  await expect(answer.locator('.dev-info')).toContainText('חיפוש ברשת')
  await expect(answer.locator('.source-chip').first()).toBeVisible()
  await page.screenshot({ path: `${SHOTS}/live-2-nasdaq-hours.png`, fullPage: true })
})

test('@live AAPL and MSFT over the last month: market tool, charts, currency, date, sources', async ({ page }) => {
  await page.locator('.suggestion').nth(2).click()
  await waitForAnswer(page)
  const answer = page.locator('.bubble.assistant')
  await expect(answer.locator('.chart')).toHaveCount(3)
  await expect(answer.locator('.md')).toContainText(/USD|דולר/)
  await expect(answer.locator('.md')).toContainText(/(ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר)|\d{1,2}[./]\d{1,2}/)
  await expect(answer.locator('.source-chip')).toHaveText([/AAPL/, /MSFT/])
  await expect(answer.locator('.dev-info')).toContainText('נתוני שוק')
  await expect(answer.locator('.dev-info')).toContainText('guard: pass')
  await page.screenshot({ path: `${SHOTS}/live-3-aapl-msft.png`, fullPage: true })
})
