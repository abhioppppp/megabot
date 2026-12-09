import { readFileSync, writeFileSync } from 'node:fs'
import path from 'node:path'

import { expect, type APIRequestContext, type Page, type TestInfo } from '@playwright/test'

import { API_URL, FIXTURES_DIR, SESSION_FILE, type E2ESession } from './environment.ts'

const READY_TIMEOUT_MS = 60_000
const POLL_INTERVAL_MS = 300

export function readSession(): E2ESession {
  return JSON.parse(readFileSync(SESSION_FILE, 'utf8')) as E2ESession
}

export function uniqueFixture(testInfo: TestInfo, fixtureName: string): { filePath: string; filename: string } {
  const stamp = `${Date.now()}-${testInfo.workerIndex}`
  const extension = path.extname(fixtureName)
  const filename = `${path.basename(fixtureName, extension)}-${stamp}${extension}`
  const original = readFileSync(path.join(FIXTURES_DIR, fixtureName), 'utf8')
  const marker = extension === '.csv' ? '' : `\n\nRun marker ${stamp}.\n`
  const content = extension === '.csv' ? original.replace('Apr,171,14', `Apr,171,14\nRun ${stamp},1,0`) : original + marker
  const filePath = testInfo.outputPath(filename)
  writeFileSync(filePath, content)
  return { filePath, filename }
}

interface UploadedDocument {
  id: string
  status: string
}

export async function uploadViaApi(request: APIRequestContext, filePath: string): Promise<string> {
  const session = readSession()
  const response = await request.post(`${API_URL}/documents`, {
    headers: { Authorization: `Bearer ${session.access_token}` },
    multipart: {
      files: { name: path.basename(filePath), mimeType: 'text/markdown', buffer: readFileSync(filePath) },
    },
  })
  expect(response.ok()).toBe(true)
  const body = (await response.json()) as { results: { outcome: string; document: UploadedDocument | null }[] }
  const documentId = body.results[0]?.document?.id
  expect(documentId).toBeTruthy()
  return documentId as string
}

export async function waitUntilReady(request: APIRequestContext, documentId: string): Promise<void> {
  const session = readSession()
  await expect
    .poll(
      async () => {
        const response = await request.get(`${API_URL}/documents/${documentId}`, {
          headers: { Authorization: `Bearer ${session.access_token}` },
        })
        return ((await response.json()) as UploadedDocument).status
      },
      { timeout: READY_TIMEOUT_MS, intervals: [POLL_INTERVAL_MS] },
    )
    .toBe('ready')
}

export async function stageStates(page: Page): Promise<string[]> {
  const steps = page.getByRole('list', { name: 'Processing steps' }).first()
  if ((await steps.count()) === 0) {
    return []
  }
  return steps.locator('li').evaluateAll((items) =>
    items.map((item) => (item.textContent ?? '').split(':').pop()?.trim() ?? ''),
  )
}

export function isInOrder(states: readonly string[]): boolean {
  const rank: Record<string, number> = { done: 0, skipped: 0, failed: 1, running: 1, waiting: 2 }
  const ranks = states.map((state) => rank[state] ?? 0)
  return ranks.every((value, index) => index === 0 || value >= (ranks[index - 1] ?? 0))
}
