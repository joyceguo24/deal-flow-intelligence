/**
 * The critical path, against a real backend: sign in, see the pipeline, submit a deck, open
 * the deal and read its triage.
 *
 * Needs the API and a worker running with a seeded firm and admin (LLM_MODE=fake works), the
 * API on http://localhost:8000 (or VITE_API_TARGET), and the admin's credentials:
 *
 *   E2E_ADMIN_EMAIL=... E2E_ADMIN_PASSWORD=... npm run e2e
 *
 * Everything the spec submits is invented.
 */
import { expect, test, type Page } from '@playwright/test'

const UUID = '[0-9a-f-]{36}'
const TRIAGE_TIMEOUT_MS = 180_000

const DECK = [
  '# Example Robotics Ltd',
  'Warehouse picking robots for mid-sized retailers.',
  'We are raising a seed round of $3,000,000.',
  'ARR of $1,200,000, growing 3x year over year.',
  'Founded in 2023 in Berlin by two robotics engineers.',
  '',
].join('\n')

function requiredEnv(name: string): string {
  const value = process.env[name]
  if (!value) throw new Error(`Set ${name} to run the end-to-end tests (see the header of this file).`)
  return value
}

async function signIn(page: Page): Promise<void> {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login/)
  await page.getByLabel('Email').fill(requiredEnv('E2E_ADMIN_EMAIL'))
  await page.getByLabel('Password').fill(requiredEnv('E2E_ADMIN_PASSWORD'))
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
}

test('sign in, submit a deck from the pipeline, open the deal and read its triage', async ({ page }) => {
  test.setTimeout(TRIAGE_TIMEOUT_MS + 60_000)
  const domain = `e2e-${Date.now()}.example`

  await test.step('sign in', () => signIn(page))

  await test.step('filter the pipeline', async () => {
    const chips = page.getByRole('group', { name: 'Fit' })
    await chips.getByRole('button', { name: 'Untriaged' }).click()
    await expect(page).toHaveURL(/fit=untriaged/)
    await chips.getByRole('button', { name: 'All' }).click()
  })

  await test.step('submit a deal', async () => {
    await page.getByRole('button', { name: 'Submit deal' }).click()
    const dialog = page.getByRole('dialog', { name: 'Submit a deal' })
    await dialog.getByLabel('Company domain').fill(domain)
    await dialog.getByLabel('Company name (optional)').fill('Example Robotics')
    await dialog.getByLabel('Files').setInputFiles({ name: 'deck.md', mimeType: 'text/markdown', buffer: Buffer.from(DECK, 'utf-8') })
    await dialog.getByRole('button', { name: 'Submit deal' }).click()
    await expect(page).toHaveURL(new RegExp(`/deals/${UUID}$`))
    await expect(page.getByText(domain)).toBeVisible()
  })

  await test.step('find the deal in the pipeline and open it', async () => {
    await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Pipeline' }).click()
    await page.getByRole('textbox', { name: 'Search by company or domain' }).fill(domain)
    await page.getByRole('button', { name: 'Search' }).click()
    const table = page.getByRole('table', { name: 'Deals' })
    await expect(table.getByText(domain)).toBeVisible()
    await table.getByRole('link').first().click()
    await expect(page).toHaveURL(new RegExp(`/deals/${UUID}`))
  })

  await test.step('wait for triage and read it', async () => {
    await expect(page.getByRole('list', { name: 'Runs' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Company snapshot' })).toBeVisible({ timeout: TRIAGE_TIMEOUT_MS })
    await expect(page.getByRole('region', { name: 'Fit with the thesis' })).toBeVisible()
    await page.getByRole('tab', { name: /Documents/ }).click()
    await expect(page.getByRole('link', { name: 'deck.md' })).toBeVisible()
  })
})
