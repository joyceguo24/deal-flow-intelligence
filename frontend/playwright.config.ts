import { defineConfig, devices } from '@playwright/test'

/**
 * End-to-end tests run against the Vite dev server, which proxies /api to a real backend.
 * Start the API and the worker first (see the header of e2e/pipeline.spec.ts), then:
 *
 *   E2E_ADMIN_EMAIL=... E2E_ADMIN_PASSWORD=... npm run e2e
 *
 * Set VITE_API_TARGET if the API is not on http://localhost:8000.
 *
 * To test the full Docker stack instead (nginx, API, worker), start it with
 * `docker compose up --build` and set E2E_BASE_URL=http://localhost:8088. No dev server
 * is started then.
 */
const PORT = 5173
const EXTERNAL_URL = process.env.E2E_BASE_URL
const BASE_URL = EXTERNAL_URL ?? `http://localhost:${PORT}`

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list']],
  use: {
    baseURL: BASE_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      // Desktop only: 1280 px and wider.
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
  ],
  webServer: EXTERNAL_URL
    ? undefined
    : {
        command: 'npm run dev',
        url: BASE_URL,
        reuseExistingServer: !process.env.CI,
        timeout: 60_000,
      },
})
