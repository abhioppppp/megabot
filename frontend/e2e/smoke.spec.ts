import { expect, test } from '@playwright/test'

import { AUTH_STORAGE_KEY, authStorageValue } from './environment.ts'
import { isInOrder, readSession, stageStates, uniqueFixture, uploadViaApi, waitUntilReady } from './helpers.ts'

const PROCESSING_TIMEOUT_MS = 60_000

test.describe('signed out', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('sends a signed-out visitor to sign in, then into the app with a session', async ({ page }) => {
    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()

    const session = readSession()
    await page.evaluate(
      ([key, value]) => window.localStorage.setItem(key, value),
      [AUTH_STORAGE_KEY, authStorageValue(session)] as const,
    )
    await page.goto('/')
    await expect(page).toHaveURL(/\/$/)
    await expect(page.getByRole('button', { name: 'New chat' })).toBeVisible()
    await expect(page.getByText(session.user.email).first()).toBeVisible()
  })
})

test('uploads a table: steps finish in order, then a store badge and a working preview', async ({ page }, testInfo) => {
  const { filePath, filename } = uniqueFixture(testInfo, 'signups.csv')
  await page.goto('/documents')
  await page.locator('input[type=file]').setInputFiles(filePath)

  const row = page.getByRole('row').filter({ hasText: filename })
  const observed: string[][] = []
  await expect
    .poll(
      async () => {
        observed.push(await stageStates(page))
        return (await row.getByText('Ready').count()) > 0
      },
      { timeout: PROCESSING_TIMEOUT_MS, intervals: [200] },
    )
    .toBe(true)
  expect(observed.every(isInOrder)).toBe(true)
  await expect(row.getByText('table', { exact: true }).filter({ visible: true })).toBeVisible()

  await page.getByRole('button', { name: `Preview ${filename}` }).click()
  const drawer = page.getByRole('dialog')
  await expect(drawer.getByRole('region', { name: /^Sample rows of / })).toContainText('Jan')
  await drawer.getByRole('tab', { name: 'Processing' }).click()
  const finalStates = await stageStates(page)
  expect(finalStates).toEqual(['done', 'done', 'done', 'done', 'skipped'])
})

test('asks a question about an uploaded document, shows sources and opens the trace', async ({ page, request }, testInfo) => {
  const { filePath } = uniqueFixture(testInfo, 'handbook.md')
  await waitUntilReady(request, await uploadViaApi(request, filePath))

  await page.goto('/')
  const composer = page.getByRole('textbox', { name: 'Message' })
  await composer.fill('What does my handbook say about onboarding?')
  await composer.press('Enter')

  await expect(page.getByRole('paragraph').filter({ hasText: 'Your documents cover this.' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Source 1:/ }).first()).toBeVisible()

  await page.getByRole('button', { name: 'View trace' }).last().click()
  const traceTabs = page.getByRole('tablist', { name: 'Trace views' })
  await expect(traceTabs).toBeVisible()
  await expect(page.getByRole('log', { name: 'Trace events' }).locator('li').first()).toBeVisible()
  await traceTabs.getByRole('tab', { name: /Graph/ }).click()
  await expect(page.locator('.react-flow').first()).toBeVisible()
})
