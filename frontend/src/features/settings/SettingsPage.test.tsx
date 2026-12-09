import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SettingsPage } from '@/features/settings/SettingsPage'
import { useAuthStore } from '@/stores/authStore'

const INTEGRATIONS = {
  tools: ['calculator', 'list_documents', 'make_chart', 'wikipedia_lookup'],
  integrations: [
    {
      name: 'github_mcp',
      label: 'GitHub (MCP)',
      state: 'failed',
      detail: 'GitHub rejected the token: Bad credentials',
      tools: [],
      account: null,
    },
  ],
}

const FLAGS = {
  flags: [
    { name: 'CACHE_ENABLED', value: true, group: 'quality', description: 'Reuse a stored answer.' },
    { name: 'SEMANTIC_CACHE_THRESHOLD', value: 0.92, group: 'quality', description: 'Minimum similarity.' },
    { name: 'OUTPUT_GUARD', value: false, group: 'safety', description: 'Scrub personal data.' },
  ],
}

const MODELS = {
  tiers: [
    {
      tier: 'router',
      label: 'Planner and router',
      models: [
        { model: 'router-a:free', position: 1, circuit: 'open', consecutive_failures: 3, retry_in_seconds: 42 },
        { model: 'router-b:free', position: 2, circuit: 'closed', consecutive_failures: 0, retry_in_seconds: null },
      ],
    },
    {
      tier: 'embedding',
      label: 'Embeddings',
      models: [{ model: 'embed:free', position: 1, circuit: 'unused', consecutive_failures: 0, retry_in_seconds: null }],
    },
  ],
  failure_threshold: 3,
  reset_seconds: 60,
  embedding_dim: 1024,
}

const QUOTA = { used: 47, limit: 50, remaining: 3, resets_at: '2026-12-09T00:00:00Z' }

const USER = {
  id: 'user-1',
  email: 'ada@example.com',
  display_name: 'Ada',
  avatar_url: null,
  created_at: '2026-01-15T10:00:00Z',
}

const RESPONSES: ReadonlyArray<[string, unknown]> = [
  ['/settings/flags', FLAGS],
  ['/settings/models', MODELS],
  ['/quota', QUOTA],
  ['/integrations', INTEGRATIONS],
]

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

function bodyFor(url: string): unknown {
  return RESPONSES.find(([path]) => url.includes(path))?.[1] ?? {}
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => jsonResponse(bodyFor(String(input)))),
  )
  useAuthStore.setState({ token: 'token', user: USER })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  useAuthStore.setState({ token: null, user: null })
})

function LocationProbe() {
  const location = useLocation()
  return <output aria-label="Current location">{location.search}</output>
}

function renderPage(search = '') {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[`/settings${search}`]}>
        <Routes>
          <Route
            path="/settings"
            element={
              <>
                <SettingsPage />
                <LocationProbe />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('SettingsPage', () => {
  it('opens on the Models tab with each tier in fallback order and failing models marked', async () => {
    renderPage()
    expect(screen.getByRole('tab', { name: 'Models' }).getAttribute('aria-selected')).toBe('true')
    const router = await screen.findByRole('list', { name: 'Planner and router models' })
    const rows = router.querySelectorAll('li')
    expect(rows[0]?.textContent).toContain('router-a:free')
    expect(rows[0]?.textContent).toContain('Failing')
    expect(rows[0]?.textContent).toContain('Skipped for about 42 seconds')
    expect(rows[1]?.textContent).toContain('Healthy')
    expect(screen.getByRole('list', { name: 'Embeddings models' }).textContent).toContain('Not used yet')
    expect(screen.getByText('1 model failing')).toBeTruthy()
  })

  it('switches tabs and keeps the choice in the address', async () => {
    renderPage()
    fireEvent.mouseDown(screen.getByRole('tab', { name: 'Quota' }), { button: 0 })
    expect(screen.getByRole('tab', { name: 'Quota' }).getAttribute('aria-selected')).toBe('true')
    expect(screen.getByRole('status', { name: 'Current location' }).textContent).toBe('?tab=quota')
    expect(await screen.findByText('Running low')).toBeTruthy()
  })

  it('falls back to the Models tab for an unknown tab', () => {
    renderPage('?tab=nope')
    expect(screen.getByRole('tab', { name: 'Models' }).getAttribute('aria-selected')).toBe('true')
  })

  it('shows the GitHub MCP status with its failure reason and the registered tools', async () => {
    renderPage('?tab=tools')
    expect(await screen.findByText('GitHub (MCP)')).toBeTruthy()
    expect(screen.getByText('Failed')).toBeTruthy()
    expect(screen.getByText('Reason: GitHub rejected the token: Bad credentials')).toBeTruthy()
    const tools = screen.getByRole('list', { name: 'Registered tools' })
    expect(tools.textContent).toContain('wikipedia_lookup')
  })

  it('lists every feature flag with its current value, grouped', async () => {
    renderPage('?tab=features')
    const quality = await screen.findByRole('list', { name: 'Answer quality flags' })
    expect(quality.textContent).toContain('CACHE_ENABLED')
    expect(quality.textContent).toContain('On')
    expect(quality.textContent).toContain('0.92')
    const safety = screen.getByRole('list', { name: 'Safety flags' })
    expect(safety.textContent).toContain('OUTPUT_GUARD')
    expect(safety.textContent).toContain('Off')
  })

  it('shows quota used, remaining, limit and reset time', async () => {
    renderPage('?tab=quota')
    const meter = await screen.findByRole('progressbar', { name: 'Daily model requests used' })
    expect(meter.getAttribute('aria-valuetext')).toBe('47 of 50 used')
    expect(screen.getByText('Remaining').nextElementSibling?.textContent).toBe('3')
    expect(screen.getByText('Daily limit').nextElementSibling?.textContent).toBe('50')
    expect(screen.getByText('Resets')).toBeTruthy()
  })

  it('shows the signed-in user and signs out', () => {
    renderPage('?tab=account')
    expect(screen.getByText('ada@example.com')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(useAuthStore.getState().token).toBeNull()
  })
})
