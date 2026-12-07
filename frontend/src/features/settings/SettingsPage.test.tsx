import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SettingsPage } from '@/features/settings/SettingsPage'

const RESPONSE = {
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

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => jsonResponse(String(input).includes('/settings/flags') ? FLAGS : RESPONSE)),
  )
})

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SettingsPage />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('SettingsPage', () => {
  it('shows the GitHub MCP status with its failure reason and the registered tools', async () => {
    renderPage()
    expect(await screen.findByText('GitHub (MCP)')).toBeTruthy()
    expect(screen.getByText('Failed')).toBeTruthy()
    expect(screen.getByText('Reason: GitHub rejected the token: Bad credentials')).toBeTruthy()
    const tools = screen.getByRole('list', { name: 'Registered tools' })
    expect(tools.textContent).toContain('wikipedia_lookup')
  })

  it('lists every feature flag with its current value, grouped', async () => {
    renderPage()
    const quality = await screen.findByRole('list', { name: 'Answer quality flags' })
    expect(quality.textContent).toContain('CACHE_ENABLED')
    expect(quality.textContent).toContain('On')
    expect(quality.textContent).toContain('0.92')
    const safety = screen.getByRole('list', { name: 'Safety flags' })
    expect(safety.textContent).toContain('OUTPUT_GUARD')
    expect(safety.textContent).toContain('Off')
  })
})
