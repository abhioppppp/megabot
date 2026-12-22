import { defineConfig } from '@playwright/test'

import {
  API_URL,
  BACKEND_DIR,
  BACKEND_ENV,
  FRONTEND_DIR,
  FRONTEND_ENV,
  STORAGE_STATE_FILE,
  WEB_PORT,
  WEB_URL,
} from './e2e/environment.ts'

const SERVER_START_TIMEOUT_MS = 180_000

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.spec.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  globalSetup: './e2e/global-setup.ts',
  use: {
    baseURL: WEB_URL,
    channel: 'chrome',
    storageState: STORAGE_STATE_FILE,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: 'uv run python -m app.scripts.reset_e2e_data && uv run alembic upgrade head && uv run uvicorn app.main:app --port 8078',
      cwd: BACKEND_DIR,
      env: BACKEND_ENV,
      url: `${API_URL}/health`,
      reuseExistingServer: false,
      timeout: SERVER_START_TIMEOUT_MS,
      stdout: 'ignore',
      stderr: 'pipe',
    },
    {
      command: `npx vite build --outDir dist-e2e --emptyOutDir && npx vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort`,
      cwd: FRONTEND_DIR,
      env: FRONTEND_ENV,
      url: WEB_URL,
      reuseExistingServer: false,
      timeout: SERVER_START_TIMEOUT_MS,
      stdout: 'ignore',
      stderr: 'pipe',
    },
  ],
})
