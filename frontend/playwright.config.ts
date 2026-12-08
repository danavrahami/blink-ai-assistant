import { defineConfig, devices } from '@playwright/test'

// Two suites:
//   npm run test:e2e        UI tests with a mocked API: fast, free, deterministic.
//   npm run test:e2e:live   The 3 example questions and the admin dashboard against the real backend (a few cents).
// The chat tests run on a Pixel 7; the admin dashboard tests switch to desktop Chrome.
const live = Boolean(process.env.E2E_LIVE)

export default defineConfig({
  testDir: './e2e',
  timeout: live ? 90_000 : 20_000,
  expect: { timeout: live ? 60_000 : 5_000 },
  fullyParallel: !live,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  grep: live ? /@live/ : undefined,
  grepInvert: live ? undefined : /@live/,
  use: {
    baseURL: 'http://localhost:5173',
    timezoneId: 'Asia/Jerusalem', // date labels must not depend on the machine running the tests
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      // Phone emulation on the locally installed Google Chrome.
      name: 'mobile-chrome',
      use: { ...devices['Pixel 7'], channel: 'chrome' },
    },
  ],
  webServer: [
    {
      command: 'npm run dev',
      url: 'http://localhost:5173',
      reuseExistingServer: true,
      timeout: 30_000,
    },
    ...(live
      ? [{
          command: '.venv/bin/uvicorn app:app --port 8000 --log-level warning',
          cwd: '../backend',
          url: 'http://127.0.0.1:8000/api/health',
          reuseExistingServer: true,
          timeout: 30_000,
        }]
      : []),
  ],
})
