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

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(RESPONSE), { status: 200, headers: { 'Content-Type': 'application/json' } })))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('SettingsPage', () => {
  it('shows the GitHub MCP status with its failure reason and the registered tools', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SettingsPage />
      </QueryClientProvider>,
    )
    expect(await screen.findByText('GitHub (MCP)')).toBeTruthy()
    expect(screen.getByText('Failed')).toBeTruthy()
    expect(screen.getByText('Reason: GitHub rejected the token: Bad credentials')).toBeTruthy()
    const tools = screen.getByRole('list', { name: 'Registered tools' })
    expect(tools.textContent).toContain('wikipedia_lookup')
  })
})
