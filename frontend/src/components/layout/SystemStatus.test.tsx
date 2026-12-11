import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SystemStatus } from '@/components/layout/SystemStatus'

const HEALTH = { api: 'ok', db: 'ok', vector: 'error', fts5: 'ok' }

const INTEGRATIONS = {
  tools: [],
  integrations: [
    { name: 'github_mcp', label: 'GitHub (MCP)', state: 'connected', detail: null, tools: ['search_code'], account: 'ada' },
  ],
}

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

const fetchMock = vi.fn(async (input: RequestInfo | URL) => jsonResponse(String(input).includes('/health') ? HEALTH : INTEGRATIONS))

beforeEach(() => {
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderStatus() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { refetchInterval: false } } })}>
      <SystemStatus />
    </QueryClientProvider>,
  )
}

function healthCalls(): number {
  return fetchMock.mock.calls.filter(([input]) => String(input).includes('/health')).length
}

describe('SystemStatus', () => {
  it('summarises the checks on the trigger and lists them in the popover', async () => {
    renderStatus()
    const trigger = await screen.findByRole('button', { name: /^System status: 1 problem\./ })
    fireEvent.click(trigger)
    const rows = screen.getByRole('list', { name: 'System checks' }).querySelectorAll('li')
    expect(Array.from(rows, (row) => row.textContent)).toEqual([
      expect.stringContaining('APIThe GenWorxBot serverWorking'),
      expect.stringContaining('DBSQLite app databaseWorking'),
      expect.stringContaining('Vectorsqlite-vec search indexProblem'),
      expect.stringContaining('GitHub (MCP)'),
    ])
    expect(screen.getByText(/^Last checked /)).toBeTruthy()
  })

  it('checks again on demand', async () => {
    renderStatus()
    fireEvent.click(await screen.findByRole('button', { name: /^System status: 1 problem\./ }))
    const before = healthCalls()
    fireEvent.click(screen.getByRole('button', { name: 'Check now' }))
    await waitFor(() => expect(healthCalls()).toBe(before + 1))
  })
})
