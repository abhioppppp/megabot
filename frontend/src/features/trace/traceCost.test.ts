import { describe, expect, it } from 'vitest'

import { costSummary } from '@/features/trace/traceCost'
import { hybridRun, traceEvent } from '@/features/trace/traceFixtures'
import { deriveSteps } from '@/features/trace/traceSteps'

describe('cost selectors', () => {
  it('takes totals and quota from the run summary', () => {
    const cost = costSummary(deriveSteps(hybridRun(), false))
    expect(cost).toMatchObject({
      recorded: true,
      requests: 4,
      llmCalls: 3,
      totalTokens: 560,
      durationMs: 1740,
      quotaRemaining: 41,
    })
    expect(cost.nodeTimes.map((node) => [node.id, node.durationMs])).toEqual([
      ['planner', 400],
      ['rag_node', 500],
      ['sql_node', 600],
      ['synthesize', 710],
    ])
  })

  it('sums llm calls when the run summary is missing', () => {
    const records = hybridRun().filter((record) => record.payload.node !== 'run_summary')
    const cost = costSummary(deriveSteps(records, false))
    expect(cost).toMatchObject({ recorded: true, requests: 3, promptTokens: 400, completionTokens: 100, quotaRemaining: null })
  })

  it('reports old runs as not recorded', () => {
    const records = [traceEvent(1, 'chat_node', 'start', { at: null }), traceEvent(2, 'chat_node', 'end', { duration: 900, at: null })]
    const cost = costSummary(deriveSteps(records, false))
    expect(cost.recorded).toBe(false)
    expect(cost.durationMs).toBe(900)
  })
})
