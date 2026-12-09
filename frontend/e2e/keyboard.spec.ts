import { expect, test, type Locator, type Page } from '@playwright/test'

import { uniqueFixture } from './helpers.ts'

const MAX_TAB_PRESSES = 80

async function tabTo(page: Page, target: Locator): Promise<void> {
  for (let press = 0; press < MAX_TAB_PRESSES; press += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) {
      return
    }
    await page.keyboard.press('Tab')
  }
  throw new Error(`Tab never reached ${target.toString()}`)
}

async function runPaletteCommand(page: Page, search: string): Promise<void> {
  await page.keyboard.press('Control+K')
  const palette = page.getByRole('dialog', { name: 'Command palette' })
  await expect(palette).toBeVisible()
  await page.keyboard.type(search)
  await page.keyboard.press('Enter')
}

test('runs the whole flow with the keyboard only', async ({ page }, testInfo) => {
  await page.goto('/')
  await page.keyboard.press('Control+Shift+O')
  await expect(page).toHaveURL(/\/$/)

  await page.keyboard.press('Shift+Escape')
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeFocused()
  await page.keyboard.type('Hello there, can you hear me?')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('paragraph').filter({ hasText: 'Hello from the E2E fake model.' })).toBeVisible()
  await expect(page).toHaveURL(/\/c\//)

  const traceTabs = page.getByRole('tablist', { name: 'Trace views' })
  const traceWasOpen = await traceTabs.isVisible()
  await page.keyboard.press('Control+.')
  if (traceWasOpen) {
    await expect(traceTabs).toBeHidden()
    await page.keyboard.press('Control+.')
  }
  await expect(traceTabs).toBeVisible()
  await tabTo(page, traceTabs.getByRole('tab', { selected: true }))
  await page.keyboard.press('ArrowRight')
  await expect(traceTabs.getByRole('tab', { selected: true })).toBeFocused()

  const { filePath, filename } = uniqueFixture(testInfo, 'handbook.md')
  const chooser = page.waitForEvent('filechooser')
  await runPaletteCommand(page, 'Upload documents')
  await (await chooser).setFiles(filePath)
  await expect(page.getByText(filename).first()).toBeVisible()

  await page.keyboard.press('Control+,')
  await expect(page).toHaveURL(/\/settings/)
  await expect(page.getByRole('tab', { name: 'Models', selected: true })).toBeVisible()
  await tabTo(page, page.getByRole('tab', { name: 'Models' }))
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('tab', { name: 'Features', selected: true })).toBeFocused()
})
