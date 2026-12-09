import { execFileSync } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'

import {
  AUTH_DIR,
  AUTH_STORAGE_KEY,
  authStorageValue,
  BACKEND_DIR,
  BACKEND_ENV,
  SESSION_FILE,
  STORAGE_STATE_FILE,
  WEB_URL,
  type E2ESession,
} from './environment.ts'

function issueSession(): E2ESession {
  const output = execFileSync('uv', ['run', 'python', '-m', 'app.scripts.e2e_token'], {
    cwd: BACKEND_DIR,
    env: { ...process.env, ...BACKEND_ENV },
    encoding: 'utf8',
  })
  return JSON.parse(output) as E2ESession
}

export default function globalSetup(): void {
  const session = issueSession()
  mkdirSync(AUTH_DIR, { recursive: true })
  writeFileSync(SESSION_FILE, JSON.stringify(session))
  const storageState = {
    cookies: [],
    origins: [{ origin: WEB_URL, localStorage: [{ name: AUTH_STORAGE_KEY, value: authStorageValue(session) }] }],
  }
  writeFileSync(STORAGE_STATE_FILE, JSON.stringify(storageState))
}
