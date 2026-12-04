import { afterEach, describe, expect, it, vi } from 'vitest'

import { fetchStoredTrace, storedTraceToRecords } from '@/features/trace/traceApi'
import { buildTimeline } from '@/features/trace/traceTimeline'
import { deriveSteps } from '@/features/trace/traceSteps'

const STORED = {
  run_id: 'user-msg-1',
  message_id: 'assistant-msg-1',
  events: [
    { seq: 4, type: 'trace', payload: { node: 'retrieval', status: 'start', data: { query: 'q' }, duration_ms: null, parent_node: 'rag_node', at_ms: 20 }, created_at: '2026-12-04T10:00:00Z' },
    { seq: 5, type: 'trace', payload: { node: 'retrieval', status: 'end', data: { vector_hits: 2, keyword_hits: 1, top_hits: [{ chunk_id: 11, parent_id: 10, vector_rank: 1, keyword_rank: null, fused_score: 0.03 }] }, duration_ms: 40, parent_node: 'rag_node', at_ms: 60 }, created_at: '2026-12-04T10:00:00Z' },
    { seq: 6, type: 'trace', payload: { node: 'context', status: 'end', data: { sources: [{ n: 1, chunk_id: 10, filename: 'usa.pdf', page: 2 }] }, duration_ms: 3, parent_node: 'rag_node', at_ms: 63 }, created_at: '2026-12-04T10:00:00Z' },
    { seq: 7, type: 'message_saved', payload: { message_id: 'assistant-msg-1' }, created_at: '2026-12-04T10:00:01Z' },
    { seq: 8, type: 'trace', payload: { broken: true }, created_at: '2026-12-04T10:00:01Z' },
  ],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('loading a stored trace', () => {
  it('keeps only valid trace events', () => {
    expect(storedTraceToRecords(STORED.events).map((record) => record.seq)).toEqual([4, 5, 6])
  })

  it('fetches the trace of an answer and resolves its run', async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL) => new Response(JSON.stringify(STORED), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    const trace = await fetchStoredTrace('thread-1', 'assistant-msg-1')
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain('/threads/thread-1/traces?message_id=assistant-msg-1')
    expect(trace.runId).toBe('user-msg-1')
    const steps = deriveSteps(trace.records, false)
    const [item] = buildTimeline(steps, [{ n: 1, document_id: 'd', filename: 'usa.pdf', page: 2, snippet: '', chunk_id: 10, score: 1 }])
    expect(item).toMatchObject({ kind: 'retrieval' })
    expect(item?.kind === 'retrieval' ? item.hits[0] : null).toMatchObject({ filename: 'usa.pdf', page: 2, cited: true })
  })
})
