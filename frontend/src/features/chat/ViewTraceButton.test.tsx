import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ViewTraceButton } from '@/features/chat/MessageActions'
import { useLayoutStore } from '@/stores/layoutStore'
import { useTraceStore } from '@/stores/traceStore'

const STORED = {
  run_id: 'user-msg-1',
  message_id: 'assistant-msg-1',
  events: [
    { seq: 1, type: 'trace', payload: { node: 'planner', status: 'start', data: {}, duration_ms: null, at_ms: 0 }, created_at: '2026-12-04T10:00:00Z' },
    { seq: 2, type: 'trace', payload: { node: 'planner', status: 'end', data: { route: 'chat' }, duration_ms: 3, at_ms: 3 }, created_at: '2026-12-04T10:00:00Z' },
  ],
}

beforeEach(() => {
  useTraceStore.getState().reset()
  useLayoutStore.setState({ tracePanelOpen: false, traceDrawerOpen: false })
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(STORED), { status: 200, headers: { 'Content-Type': 'application/json' } })))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('View trace', () => {
  it('loads the stored events of an answer into the panel', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ViewTraceButton threadId="thread-1" messageId="assistant-msg-1" runId={null} />
      </QueryClientProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'View trace' }))
    await waitFor(() => expect(useTraceStore.getState().activeRunId).toBe('user-msg-1'))
    const run = useTraceStore.getState().runs['user-msg-1']
    expect(run).toMatchObject({ live: false, source: 'history' })
    expect(run?.records.map((record) => record.seq)).toEqual([1, 2])
    expect(useTraceStore.getState().messageRuns['assistant-msg-1']).toBe('user-msg-1')
    expect(useLayoutStore.getState().tracePanelOpen).toBe(true)
  })
})
