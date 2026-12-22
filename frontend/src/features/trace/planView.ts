import { decisionFromData, type DecisionView } from '@/features/trace/decisionView'
import type { TraceStep } from '@/features/trace/traceSteps'

export type PlanRoute = 'chat' | 'rag' | 'sql' | 'hybrid' | 'tool' | 'refused'
export type PlanPart = 'documents' | 'data' | 'tool'

export interface DroppedPart {
  part: PlanPart
  reason: string
}

export interface PlanView {
  route: PlanRoute
  parts: PlanPart[]
  dropped: DroppedPart[]
  reason: string
  intent: string
  rewrittenQuery: string
  safe: boolean
  source: string
  mode: string
  fallbackUsed: boolean
  plannerError: string | null
  documentsFirst: boolean
  toolName: string | null
  decision: DecisionView | null
}

const PART_ORDER: readonly PlanPart[] = ['documents', 'data', 'tool']
const ROUTE_PARTS: Record<Exclude<PlanRoute, 'hybrid' | 'refused'>, PlanPart[]> = {
  chat: [],
  rag: ['documents'],
  sql: ['data'],
  tool: ['tool'],
}
const ROUTES: ReadonlySet<string> = new Set(['chat', 'rag', 'sql', 'hybrid', 'tool'])

function isPart(value: unknown): value is PlanPart {
  return typeof value === 'string' && (PART_ORDER as readonly string[]).includes(value)
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function readParts(route: PlanRoute, combine: unknown): PlanPart[] {
  if (route === 'refused') {
    return []
  }
  const requested = route === 'hybrid' ? (Array.isArray(combine) ? combine.filter(isPart) : []) : ROUTE_PARTS[route]
  return PART_ORDER.filter((part) => requested.includes(part))
}

function readDropped(value: unknown): DroppedPart[] {
  if (!Array.isArray(value)) {
    return []
  }
  return value
    .map(asRecord)
    .filter((item) => isPart(item.part))
    .map((item) => ({ part: item.part as PlanPart, reason: asText(item.reason) }))
}

export function planFromData(data: Record<string, unknown>): PlanView | null {
  const plan = asRecord(data.plan)
  if (typeof plan.route !== 'string' || !ROUTES.has(plan.route)) {
    return null
  }
  const safe = plan.safe !== false
  const route: PlanRoute = safe ? (plan.route as PlanRoute) : 'refused'
  const toolCall = asRecord(plan.tool_call)
  return {
    route,
    parts: readParts(route, plan.combine),
    dropped: readDropped(data.dropped),
    reason: asText(plan.reason) || asText(data.reason),
    intent: asText(plan.intent),
    rewrittenQuery: asText(plan.rewritten_query),
    safe,
    source: asText(data.source),
    mode: asText(data.mode) || 'auto',
    fallbackUsed: data.fallback_used === true,
    plannerError: typeof data.planner_error === 'string' ? data.planner_error : null,
    documentsFirst: plan.documents_first === true,
    toolName: typeof toolCall.tool === 'string' ? toolCall.tool : null,
    decision: decisionFromData(data.decision),
  }
}

export function readPlan(steps: TraceStep[]): PlanView | null {
  const step = steps.find((candidate) => candidate.node === 'plan')
  return step === undefined ? null : planFromData(step.output)
}
