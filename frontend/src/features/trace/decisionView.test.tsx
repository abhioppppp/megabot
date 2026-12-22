import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { PlanStepCard } from '@/features/trace/cards/PlanStepCard'
import { decisionFromData, fallbackText } from '@/features/trace/decisionView'
import { planFromData, type PlanView } from '@/features/trace/planView'
import { planData } from '@/features/trace/traceFixtures'
import type { TraceStep } from '@/features/trace/traceSteps'

afterEach(cleanup)

function decisionData(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    model: 'perplexity/pplx-decider-v1.3:free',
    offered: ['chat', 'rag', 'sql'],
    agent: 'rag',
    agent_probability: 0.82,
    probabilities: { chat: 0.1, rag: 0.82, sql: 0.08 },
    guard: 0.03,
    needs_rewrite: 0.12,
    multi_hop: 0.64,
    documents_first: null,
    refused_questions: [],
    fallback_used: false,
    fallback_reason: null,
    fallback_detail: null,
    latency_ms: 420,
    requests: 1,
    ...extra,
  }
}

function planWith(decision: Record<string, unknown> | null, source = 'decision'): PlanView {
  const view = planFromData(planData('rag', { source, decision }))
  if (view === null) {
    throw new Error('invalid plan fixture')
  }
  return view
}

function planStep(): TraceStep {
  return { id: 'plan', node: 'plan', parent: 'planner', status: 'done', seq: 2, startedAt: 0, endedAt: 1, durationMs: 1, input: {}, output: {} }
}

describe('decision view', () => {
  it('reads every option sorted by probability', () => {
    const decision = decisionFromData(decisionData())
    expect(decision?.agent).toBe('rag')
    expect(decision?.options).toEqual([
      { agent: 'rag', probability: 0.82 },
      { agent: 'chat', probability: 0.1 },
      { agent: 'sql', probability: 0.08 },
    ])
    expect(decision?.multiHop).toBe(0.64)
  })

  it('returns null without decision data and keeps old plans working', () => {
    expect(decisionFromData(null)).toBeNull()
    expect(planWith(null, 'planner').decision).toBeNull()
  })

  it('explains why the LLM planner ran', () => {
    const decision = decisionFromData(decisionData({ fallback_used: true, fallback_reason: 'low_confidence', fallback_detail: 'rag at 0.55 < 0.70' }))
    expect(decision).not.toBeNull()
    expect(fallbackText(decision!)).toBe('agent confidence was below the threshold (rag at 0.55 < 0.70)')
  })

  it.each([
    ['message_too_long', 'the message was too long for the decision model to read in full'],
    ['tool_matches_document', 'a tool was chosen but the question names one of your documents'],
  ])('labels the %s fallback', (reason, label) => {
    const decision = decisionFromData(decisionData({ fallback_used: true, fallback_reason: reason, agent: null, probabilities: {} }))
    expect(decision).not.toBeNull()
    expect(fallbackText(decision!)).toBe(label)
  })

  it('shows the chosen agent, each probability, the hints and the fallback in the plan card', () => {
    render(<PlanStepCard step={planStep()} planner={null} plan={planWith(decisionData({ fallback_used: true, fallback_reason: 'rewrite_needed' }))} />)
    expect(screen.getByText(/decided by decision model/)).toBeTruthy()
    expect(screen.getByLabelText('Documents 82%')).toBeTruthy()
    expect(screen.getByLabelText('Chat 10%')).toBeTruthy()
    expect(screen.getByLabelText('Data 8%')).toBeTruthy()
    expect(screen.getByText('Needs rewrite').nextSibling?.textContent).toBe('12%')
    expect(screen.getByText('Multi-hop').nextSibling?.textContent).toBe('64%')
    expect(screen.getByTestId('decision-fallback').textContent).toBe('LLM planner: ran because the question depends on earlier messages')
  })

  it('says when the LLM planner was not needed', () => {
    render(<PlanStepCard step={planStep()} planner={null} plan={planWith(decisionData())} />)
    expect(screen.getByTestId('decision-fallback').textContent).toBe('LLM planner: not needed')
  })
})
