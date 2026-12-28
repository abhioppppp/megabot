import type { Citation } from '@/features/chat/chatApi'
import { planFromData, type PlanView } from '@/features/trace/planView'
import { retrievalDecisionFromData, type RetrievalDecisionView } from '@/features/trace/retrievalDecisionView'
import { LLM_CALL_NODE, RUN_SUMMARY_NODE, type TraceStep } from '@/features/trace/traceSteps'

export interface RetrievalHitRow {
  chunkId: number
  sourceChunkId: number
  filename: string | null
  page: number | null
  vectorRank: number | null
  keywordRank: number | null
  fusedScore: number
  cited: boolean
}

export type TimelineItem =
  | { kind: 'plan'; key: string; step: TraceStep; planner: TraceStep | null; plan: PlanView }
  | { kind: 'retrieval'; key: string; step: TraceStep; hits: RetrievalHitRow[] }
  | { kind: 'retrieval_decision'; key: string; step: TraceStep; view: RetrievalDecisionView }
  | { kind: 'sql'; key: string; step: TraceStep; repairs: TraceStep[]; validated: TraceStep | null; executed: TraceStep | null }
  | { kind: 'tool'; key: string; step: TraceStep }
  | { kind: 'llm'; key: string; step: TraceStep }
  | { kind: 'skipped'; key: string; step: TraceStep }
  | { kind: 'summary'; key: string; step: TraceStep }
  | { kind: 'cache'; key: string; step: TraceStep }
  | { kind: 'critic_verdict'; key: string; step: TraceStep }
  | { kind: 'critic_retry'; key: string; step: TraceStep }
  | { kind: 'guard'; key: string; step: TraceStep }
  | { kind: 'memory'; key: string; step: TraceStep }
  | { kind: 'step'; key: string; step: TraceStep }

interface ContextSource {
  chunkId: number
  filename: string
  page: number | null
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function contextSources(steps: TraceStep[], from: number): ContextSource[] {
  const context = steps.slice(from).find((step) => step.node === 'context')
  const sources = context?.output.sources
  if (!Array.isArray(sources)) {
    return []
  }
  return sources.map(asRecord).flatMap((source) => {
    const chunkId = asNumber(source.chunk_id)
    return chunkId === null ? [] : [{ chunkId, filename: String(source.filename ?? ''), page: asNumber(source.page) }]
  })
}

export function retrievalHits(steps: TraceStep[], index: number, citations: Citation[]): RetrievalHitRow[] {
  const hits = steps[index]?.output.top_hits
  if (!Array.isArray(hits)) {
    return []
  }
  const sources = contextSources(steps, index)
  const cited = new Set(citations.map((citation) => citation.chunk_id))
  return hits.map(asRecord).flatMap((hit) => {
    const chunkId = asNumber(hit.chunk_id)
    if (chunkId === null) {
      return []
    }
    const sourceChunkId = asNumber(hit.parent_id) ?? chunkId
    const source = sources.find((candidate) => candidate.chunkId === sourceChunkId)
    return [
      {
        chunkId,
        sourceChunkId,
        filename: source?.filename ?? null,
        page: source?.page ?? null,
        vectorRank: asNumber(hit.vector_rank),
        keywordRank: asNumber(hit.keyword_rank),
        fusedScore: asNumber(hit.fused_score) ?? 0,
        cited: cited.has(sourceChunkId),
      },
    ]
  })
}

const SQL_FOLLOW_UPS: ReadonlySet<string> = new Set(['sql_repair', 'sql_validated', 'sql_executed'])

function attachToSql(item: Extract<TimelineItem, { kind: 'sql' }>, step: TraceStep): void {
  if (step.node === 'sql_repair') item.repairs.push(step)
  if (step.node === 'sql_validated') item.validated = step
  if (step.node === 'sql_executed') item.executed = step
}

function simpleItem(step: TraceStep): TimelineItem {
  const key = step.id
  if (step.status === 'skipped') return { kind: 'skipped', key, step }
  if (step.node === LLM_CALL_NODE) return { kind: 'llm', key, step }
  if (step.node === RUN_SUMMARY_NODE) return { kind: 'summary', key, step }
  if (step.node === 'tool_node') return { kind: 'tool', key, step }
  if (step.node === 'cache_hit' || step.node === 'cache_miss') return { kind: 'cache', key, step }
  if (step.node === 'critic_verdict') return { kind: 'critic_verdict', key, step }
  if (step.node === 'critic_retry') return { kind: 'critic_retry', key, step }
  if (step.node === 'guard_applied') return { kind: 'guard', key, step }
  if (step.node === 'summary_memory') return { kind: 'memory', key, step }
  return { kind: 'step', key, step }
}

export function buildTimeline(steps: TraceStep[], citations: Citation[]): TimelineItem[] {
  const items: TimelineItem[] = []
  const planner = steps.find((step) => step.node === 'planner') ?? null
  const plan = steps.find((step) => step.node === 'plan')
  const planView = plan === undefined ? null : planFromData(plan.output)
  let currentSql: Extract<TimelineItem, { kind: 'sql' }> | null = null
  steps.forEach((step, index) => {
    if (step.node === 'planner' && planView !== null) {
      return
    }
    if (step.node === 'plan' && planView !== null) {
      items.push({ kind: 'plan', key: step.id, step, planner, plan: planView })
      return
    }
    if (step.node === 'retrieval' && step.status !== 'skipped') {
      items.push({ kind: 'retrieval', key: step.id, step, hits: retrievalHits(steps, index, citations) })
      return
    }
    if (step.node === 'decide_retrieval' && step.status !== 'running') {
      const context = steps.slice(index).find((candidate) => candidate.node === 'context')
      const view = retrievalDecisionFromData(step.output, context?.output ?? null)
      if (view !== null) {
        items.push({ kind: 'retrieval_decision', key: step.id, step, view })
        return
      }
    }
    if (step.node === 'sql_generated') {
      currentSql = { kind: 'sql', key: step.id, step, repairs: [], validated: null, executed: null }
      items.push(currentSql)
      return
    }
    if (SQL_FOLLOW_UPS.has(step.node) && currentSql !== null) {
      attachToSql(currentSql, step)
      return
    }
    items.push(simpleItem(step))
  })
  return items
}
