import { describe, expect, it } from 'vitest'

import { planData, traceEvent } from '@/features/trace/traceFixtures'
import { graphEdgeStates, graphNodeViews, visibleEdges } from '@/features/trace/traceGraph'
import { deriveRunStatus, deriveSteps } from '@/features/trace/traceSteps'
import { buildTimeline } from '@/features/trace/traceTimeline'
import type { TraceRecord } from '@/features/trace/traceTypes'

function cacheHitRun(): TraceRecord[] {
  return [
    traceEvent(1, 'cache_hit', 'start', { data: { match: 'exact', route: 'rag', requests_saved: 3 } }),
    traceEvent(2, 'cache_hit', 'end', { data: { match: 'exact', route: 'rag', requests_saved: 3, chat_requests: 0 }, duration: 2 }),
    traceEvent(3, 'run_summary', 'end', { data: { requests: 0, route: 'rag', status: 'ok' } }),
  ]
}

function criticRun(): TraceRecord[] {
  return [
    traceEvent(1, 'cache_miss', 'start', { data: { semantic: false } }),
    traceEvent(2, 'cache_miss', 'end', { data: { semantic: false }, duration: 1 }),
    traceEvent(3, 'planner', 'start'),
    traceEvent(4, 'planner', 'end', { duration: 5, data: { route: 'rag' } }),
    traceEvent(5, 'plan', 'end', { data: planData('rag') }),
    traceEvent(6, 'rag_node', 'start', { parent: 'planner' }),
    traceEvent(7, 'critic_verdict', 'start', { parent: 'rag_node', data: { kind: 'llm', attempt: 1 } }),
    traceEvent(8, 'critic_verdict', 'end', { parent: 'rag_node', data: { grounded: false, unsupported_claims: ['Ada founded it.'] } }),
    traceEvent(9, 'critic_retry', 'start', { parent: 'rag_node', data: { attempt: 1, strategy: 'stricter_prompt' } }),
    traceEvent(10, 'critic_retry', 'end', { parent: 'rag_node', data: { sources: 1 } }),
    traceEvent(11, 'rag_node', 'end', { parent: 'planner', data: { sources: [{ n: 1 }] } }),
    traceEvent(12, 'synthesize', 'start'),
    traceEvent(13, 'synthesize', 'end', { data: { citations: 1 } }),
    traceEvent(14, 'guard_applied', 'start', { data: { scrubbed: { card: 1 }, blocked: false } }),
    traceEvent(15, 'guard_applied', 'end', { data: { scrubbed: { card: 1 }, blocked: false } }),
    traceEvent(16, 'summary_memory', 'start', { data: { messages: 6, had_summary: false } }),
    traceEvent(17, 'summary_memory', 'end', { data: { summarized_until: 6, characters: 120 } }),
    traceEvent(18, 'run_summary', 'end', { data: { requests: 4, route: 'rag', status: 'ok' } }),
  ]
}

function viewsOf(records: TraceRecord[]) {
  const steps = deriveSteps(records, false)
  return Object.fromEntries(graphNodeViews(steps, deriveRunStatus(steps, false)).map((view) => [view.id, view]))
}

describe('safeguard trace steps', () => {
  it('gives each safeguard step its own timeline card', () => {
    const kinds = buildTimeline(deriveSteps(criticRun(), false), []).map((item) => item.kind)
    expect(kinds).toEqual([
      'cache',
      'plan',
      'step',
      'critic_verdict',
      'critic_retry',
      'step',
      'guard',
      'memory',
      'summary',
    ])
  })

  it('merges start and end data so cards see the inputs and the result', () => {
    const verdict = buildTimeline(deriveSteps(criticRun(), false), []).find((item) => item.kind === 'critic_verdict')
    expect(verdict?.step.input.attempt).toBe(1)
    expect(verdict?.step.output.unsupported_claims).toEqual(['Ada founded it.'])
  })

  it('adds Cache, Critic and Guard graph nodes only when they ran', () => {
    const nodes = viewsOf(criticRun())
    expect(nodes.cache).toMatchObject({ state: 'done', detail: 'miss' })
    expect(nodes.critic).toMatchObject({ state: 'done', detail: '1 retry' })
    expect(nodes.guard).toMatchObject({ state: 'done', detail: '1 scrubbed' })

    const edges = graphEdgeStates(deriveSteps(criticRun(), false))
    expect(edges['cache->planner']).toBe('taken')
    expect(edges['rag_node->critic']).toBe('taken')
    expect(edges['synthesize->guard']).toBe('taken')
    expect(edges['sql_node->critic']).toBeUndefined()
  })

  it('shows a cache hit with every agent untouched', () => {
    const nodes = viewsOf(cacheHitRun())
    expect(nodes.cache).toMatchObject({ state: 'done', detail: 'hit' })
    expect(nodes.planner?.state).toBe('not_taken')
    expect(nodes.rag_node?.state).toBe('not_taken')
    expect(nodes.critic).toBeUndefined()
    expect(nodes.guard).toBeUndefined()
  })

  it('keeps the plain graph when no safeguard ran', () => {
    const records = [
      traceEvent(1, 'planner', 'start'),
      traceEvent(2, 'planner', 'end', { duration: 5 }),
      traceEvent(3, 'plan', 'end', { data: planData('chat') }),
    ]
    const steps = deriveSteps(records, false)
    expect(graphNodeViews(steps, 'done').map((view) => view.id)).toEqual([
      'planner',
      'rag_node',
      'sql_node',
      'tool_node',
      'chat_node',
      'synthesize',
    ])
    expect(visibleEdges(steps).some((spec) => spec.source === 'cache' || spec.target === 'guard')).toBe(false)
  })
})
