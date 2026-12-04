import { GRAPH_NODES, type GraphNodeId, type RouteTone } from '@/features/trace/traceGraph'
import { LLM_CALL_NODE, runDurationMs, runSummaryStep, type TraceStep } from '@/features/trace/traceSteps'

export interface NodeTime {
  id: GraphNodeId
  label: string
  tone: RouteTone
  durationMs: number
}

export interface CostSummary {
  recorded: boolean
  requests: number
  llmCalls: number
  promptTokens: number
  completionTokens: number
  totalTokens: number
  durationMs: number | null
  quotaRemaining: number | null
  nodeTimes: NodeTime[]
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

export function nodeTimes(steps: TraceStep[]): NodeTime[] {
  return GRAPH_NODES.flatMap((spec) => {
    const total = steps
      .filter((step) => step.node === spec.id && step.durationMs !== null)
      .reduce((sum, step) => sum + (step.durationMs ?? 0), 0)
    const ran = steps.some((step) => step.node === spec.id && step.status !== 'skipped')
    return ran ? [{ id: spec.id, label: spec.label, tone: spec.tone, durationMs: total }] : []
  })
}

function callTotals(calls: TraceStep[]) {
  return calls.reduce(
    (totals, call) => ({
      requests: totals.requests + numberOr(call.output.requests, 0),
      promptTokens: totals.promptTokens + numberOr(call.output.prompt_tokens, 0),
      completionTokens: totals.completionTokens + numberOr(call.output.completion_tokens, 0),
    }),
    { requests: 0, promptTokens: 0, completionTokens: 0 },
  )
}

export function costSummary(steps: TraceStep[]): CostSummary {
  const calls = steps.filter((step) => step.node === LLM_CALL_NODE)
  const summary = runSummaryStep(steps)?.output
  const totals = callTotals(calls)
  const promptTokens = numberOr(summary?.prompt_tokens, totals.promptTokens)
  const completionTokens = numberOr(summary?.completion_tokens, totals.completionTokens)
  return {
    recorded: summary !== undefined || calls.length > 0,
    requests: numberOr(summary?.requests, totals.requests),
    llmCalls: numberOr(summary?.llm_calls, calls.length),
    promptTokens,
    completionTokens,
    totalTokens: numberOr(summary?.total_tokens, promptTokens + completionTokens),
    durationMs: runDurationMs(steps),
    quotaRemaining: typeof summary?.quota_remaining === 'number' ? summary.quota_remaining : null,
    nodeTimes: nodeTimes(steps),
  }
}
