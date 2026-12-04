import { describe, expect, it } from 'vitest'

import { hybridRun, planData, traceEvent } from '@/features/trace/traceFixtures'
import { graphEdgeStates, graphNodeViews, type GraphNodeId } from '@/features/trace/traceGraph'
import { deriveRunStatus, deriveSteps } from '@/features/trace/traceSteps'

function statesOf(records: ReturnType<typeof hybridRun>, live: boolean) {
  const steps = deriveSteps(records, live)
  const views = graphNodeViews(steps, deriveRunStatus(steps, live))
  return Object.fromEntries(views.map((view) => [view.id, view])) as Record<GraphNodeId, (typeof views)[number]>
}

describe('graph highlight mapping', () => {
  it('marks the taken path, the skipped part and the untaken nodes of a finished hybrid run', () => {
    const nodes = statesOf(hybridRun(), false)
    expect(nodes.planner.state).toBe('done')
    expect(nodes.rag_node).toMatchObject({ state: 'done', detail: '2 chunks', durationMs: 500 })
    expect(nodes.sql_node).toMatchObject({ state: 'done', detail: '1 row' })
    expect(nodes.tool_node).toMatchObject({ state: 'skipped', reason: 'there is no tool named send_email' })
    expect(nodes.chat_node.state).toBe('not_taken')
    expect(nodes.synthesize.state).toBe('done')

    const edges = graphEdgeStates(deriveSteps(hybridRun(), false))
    expect(edges['planner->rag_node']).toBe('taken')
    expect(edges['planner->sql_node']).toBe('taken')
    expect(edges['rag_node->synthesize']).toBe('taken')
    expect(edges['sql_node->synthesize']).toBe('taken')
    expect(edges['planner->tool_node']).toBe('idle')
    expect(edges['planner->chat_node']).toBe('idle')
  })

  it('shows parallel agents running and unplanned nodes as not taken while live', () => {
    const records = hybridRun().slice(0, 6)
    const nodes = statesOf(records, true)
    expect(nodes.rag_node.state).toBe('running')
    expect(nodes.sql_node.state).toBe('running')
    expect(nodes.chat_node.state).toBe('not_taken')
    expect(nodes.synthesize.state).toBe('idle')
    const edges = graphEdgeStates(deriveSteps(records, true))
    expect(edges['planner->rag_node']).toBe('active')
    expect(edges['planner->sql_node']).toBe('active')
  })

  it('marks a failed agent as error with its message', () => {
    const records = [
      traceEvent(1, 'planner', 'start'),
      traceEvent(2, 'planner', 'end', { duration: 5 }),
      traceEvent(3, 'plan', 'end', { data: planData('sql') }),
      traceEvent(4, 'sql_node', 'start', { parent: 'planner' }),
      traceEvent(5, 'sql_node', 'end', { parent: 'planner', duration: 30, data: { error: 'no working query' } }),
    ]
    const nodes = statesOf(records, false)
    expect(nodes.sql_node).toMatchObject({ state: 'error', reason: 'no working query' })
    expect(nodes.rag_node.state).toBe('not_taken')
  })
})
