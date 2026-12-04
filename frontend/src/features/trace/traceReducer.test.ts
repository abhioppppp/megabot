import { describe, expect, it } from 'vitest'

import { hybridRun, traceEvent } from '@/features/trace/traceFixtures'
import { EMPTY_TRACE_STATE, traceReducer, type TraceState } from '@/features/trace/traceReducer'
import { deriveRunStatus, deriveSteps } from '@/features/trace/traceSteps'

function receive(state: TraceState, records: ReturnType<typeof hybridRun>): TraceState {
  return traceReducer(state, { type: 'events_received', runId: 'run-1', records })
}

describe('traceReducer', () => {
  it('orders out-of-order events by seq and ignores duplicates', () => {
    const [first, second, third] = hybridRun()
    let state = traceReducer(EMPTY_TRACE_STATE, { type: 'run_started', runId: 'run-1' })
    state = receive(state, [third!])
    state = receive(state, [first!, third!])
    state = receive(state, [second!])
    expect(state.runs['run-1']?.records.map((record) => record.seq)).toEqual([1, 2, 3])
    expect(state.runs['run-1']?.live).toBe(true)
  })

  it('derives the same steps whatever order the events arrived in', () => {
    const records = hybridRun()
    const shuffled = [...records].reverse()
    const state = receive(EMPTY_TRACE_STATE, shuffled)
    const steps = deriveSteps(state.runs['run-1']!.records, false)
    expect(steps.map((step) => step.node)).toEqual(deriveSteps(records, false).map((step) => step.node))
    expect(steps.find((step) => step.node === 'rag_node')?.durationMs).toBe(500)
  })

  it('keeps a step without an end event running while live and marks it incomplete afterwards', () => {
    const records = [traceEvent(1, 'planner', 'start'), traceEvent(2, 'sql_node', 'start', { parent: 'planner' })]
    expect(deriveSteps(records, true).map((step) => step.status)).toEqual(['running', 'running'])
    expect(deriveSteps(records, false).map((step) => step.status)).toEqual(['incomplete', 'incomplete'])
    expect(deriveRunStatus(deriveSteps(records, false), false)).toBe('incomplete')
  })

  it('builds a step from an end event whose start never arrived', () => {
    const [step] = deriveSteps([traceEvent(5, 'rag_node', 'end', { duration: 200, at: 700 })], false)
    expect(step).toMatchObject({ node: 'rag_node', status: 'done', startedAt: 500, durationMs: 200 })
  })

  it('does not let a stored trace overwrite a run that is still streaming', () => {
    let state = traceReducer(EMPTY_TRACE_STATE, { type: 'run_started', runId: 'run-1' })
    state = receive(state, [traceEvent(1, 'planner', 'start')])
    state = traceReducer(state, { type: 'history_loaded', runId: 'run-1', records: [] })
    expect(state.runs['run-1']?.records).toHaveLength(1)
    state = traceReducer(state, { type: 'run_finished', runId: 'run-1' })
    state = traceReducer(state, { type: 'history_loaded', runId: 'run-1', records: hybridRun() })
    expect(state.runs['run-1']).toMatchObject({ live: false, source: 'history' })
    expect(state.runs['run-1']?.records).toHaveLength(13)
  })

  it('reads the run status from the run summary', () => {
    expect(deriveRunStatus(deriveSteps(hybridRun(), false), false)).toBe('done')
    const cancelled = [traceEvent(1, 'run_summary', 'end', { data: { status: 'cancelled' } })]
    expect(deriveRunStatus(deriveSteps(cancelled, true), true)).toBe('cancelled')
  })
})
