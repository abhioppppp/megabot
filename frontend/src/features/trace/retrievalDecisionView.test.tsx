import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { RetrievalDecisionCard } from '@/features/trace/cards/RetrievalDecisionCard'
import { formatPath, hintText, retrievalDecisionFromData } from '@/features/trace/retrievalDecisionView'
import { graphNodeViews } from '@/features/trace/traceGraph'
import { buildTimeline } from '@/features/trace/traceTimeline'
import type { TraceStep } from '@/features/trace/traceSteps'

afterEach(cleanup)

function step(node: string, output: Record<string, unknown>, seq = 1, parent: string | null = 'rag_node'): TraceStep {
  return { id: `${node}-${seq}`, node, parent, status: 'done', seq, startedAt: 0, endedAt: 1, durationMs: 1, input: {}, output }
}

function graphDecision(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    decision: 'graph',
    reason: 'graph_found_chunks',
    reason_text: 'The entity graph ranks passages that normal search missed.',
    hint: null,
    threshold: 0.3,
    entities: ['Ravi Menon'],
    short_names: ['ravi -> Ravi Menon'],
    seed_passages: 2,
    candidate_count: 2,
    candidates: [
      { chunk_id: 12, score: 0.0812, hop: 1, path: ['Ravi', 'Project Atlas'], path_from: 'question', chosen: true },
      { chunk_id: 30, score: 0.0301, hop: 1, path: ['Cobalt', 'Nimbus Systems'], path_from: 'found_passage', chosen: false },
    ],
    normal_slots: 8,
    graph_slots_used: 1,
    ...extra,
  }
}

const CONTEXT = { sources: [{ n: 1, chunk_id: 3, filename: 'notes.pdf', page: 1 }, { n: 2, chunk_id: 12, filename: 'atlas.pdf', page: 2, origin: 'graph', path: ['Ravi', 'Project Atlas'] }] }

describe('retrieval decision view', () => {
  it('reads the decision, the entity paths and the file names from the context step', () => {
    const view = retrievalDecisionFromData(graphDecision(), CONTEXT)

    expect(view?.mode).toBe('graph')
    expect(view?.candidates.map((candidate) => formatPath(candidate.path))).toEqual(['Ravi → Project Atlas', 'Cobalt → Nimbus Systems'])
    expect(view?.candidates[0]?.filename).toBe('atlas.pdf')
    expect(view?.candidates[1]?.filename).toBeNull()
    expect(view?.candidates.map((candidate) => [candidate.pathFrom, candidate.score])).toEqual([['question', 0.0812], ['found_passage', 0.0301]])
    expect(view?.shortNames).toEqual(['ravi -> Ravi Menon'])
    expect(view?.seedPassages).toBe(2)
  })

  it('ignores data that is not a retrieval decision', () => {
    expect(retrievalDecisionFromData({ decision: 'maybe' })).toBeNull()
    expect(retrievalDecisionFromData({})).toBeNull()
  })

  it('explains the hint, with and without one', () => {
    const withHint = retrievalDecisionFromData(graphDecision({ hint: 0.12, decision: 'normal', reason: 'hint_below_threshold' }))
    const withoutHint = retrievalDecisionFromData(graphDecision())

    expect(withHint && hintText(withHint)).toBe('12% (threshold 30%)')
    expect(withoutHint && hintText(withoutHint)).toBe('not given, graph check decides')
  })

  it('shows the decision, its reason and the entity path in the card', () => {
    const view = retrievalDecisionFromData(graphDecision(), CONTEXT)
    if (view === null) throw new Error('fixture must parse')

    render(<ol><RetrievalDecisionCard step={step('decide_retrieval', graphDecision())} view={view} /></ol>)

    expect(screen.getByText(/Graph · 1 graph passage added/)).toBeTruthy()
    expect(screen.getAllByTestId('graph-path').map((node) => node.textContent)).toEqual([
      'Ravi → Project Atlas',
      'Cobalt → Nimbus Systems',
    ])
    expect(screen.getByText('in context')).toBeTruthy()
    expect(screen.getByText('from a found passage')).toBeTruthy()
    expect(screen.getByText('atlas.pdf · 1 hop · score 0.0812')).toBeTruthy()
    expect(screen.getByText('Short names').nextSibling?.textContent).toBe('ravi -> Ravi Menon')
    expect(screen.getByText('Seed passages').nextSibling?.textContent).toBe('2 found by normal search')
    expect(screen.getByText('Sources').nextSibling?.textContent).toBe('8 normal · 1 graph')
  })

  it('keeps a normal decision collapsed with its reason in the summary', () => {
    const data = graphDecision({ decision: 'normal', reason: 'no_graph_seeds', reason_text: 'No known entity appears in the question.', candidates: [], candidate_count: 0 })
    const view = retrievalDecisionFromData(data)
    if (view === null) throw new Error('fixture must parse')

    render(<ol><RetrievalDecisionCard step={step('decide_retrieval', data)} view={view} /></ol>)

    expect(screen.getByText('Normal search · No known entity appears in the question.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Expand Retrieval decision' }))
    expect(screen.queryByTestId('graph-candidate')).toBeNull()
  })

  it('puts the decision in the timeline and the graph count on the RAG node', () => {
    const steps = [
      step('rag_node', { sources: [{}, {}], graph_sources: 1 }, 1, 'planner'),
      step('retrieval', { top_hits: [] }, 2),
      step('decide_retrieval', graphDecision(), 3),
      step('context', CONTEXT, 4),
    ]

    const kinds = buildTimeline(steps, []).map((item) => item.kind)
    const rag = graphNodeViews(steps, 'done').find((view) => view.id === 'rag_node')

    expect(kinds).toContain('retrieval_decision')
    expect(rag?.detail).toBe('2 chunks · 1 graph')
  })
})
