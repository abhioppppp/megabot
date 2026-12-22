export type DecisionAgent = 'chat' | 'rag' | 'sql' | 'tool' | 'hybrid'

export interface DecisionOption {
  agent: DecisionAgent
  probability: number
}

export interface DecisionView {
  model: string | null
  agent: DecisionAgent | null
  agentProbability: number | null
  options: DecisionOption[]
  guard: number | null
  needsRewrite: number | null
  multiHop: number | null
  documentsFirst: number | null
  fallbackUsed: boolean
  fallbackReason: string | null
  fallbackDetail: string | null
  latencyMs: number | null
  requests: number
}

const AGENTS: readonly DecisionAgent[] = ['chat', 'rag', 'sql', 'tool', 'hybrid']

export const FALLBACK_REASON_LABEL: Record<string, string> = {
  rewrite_needed: 'the question depends on earlier messages',
  low_confidence: 'agent confidence was below the threshold',
  uncertain_guard: 'the safety check was uncertain',
  unavailable_agent: 'the model chose an agent you cannot use',
  refused: 'the model refused to answer',
  invalid_response: 'the reply was invalid',
  timeout: 'the decision timed out',
  error: 'the decision request failed',
  message_too_long: 'the message was too long for the decision model to read in full',
  tool_matches_document: 'a tool was chosen but the question names one of your documents',
}

function isAgent(value: unknown): value is DecisionAgent {
  return typeof value === 'string' && (AGENTS as readonly string[]).includes(value)
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function asText(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null
}

function readOptions(value: unknown, offered: unknown): DecisionOption[] {
  const probabilities = asRecord(value) ?? {}
  const offeredAgents = Array.isArray(offered) ? offered.filter(isAgent) : []
  const agents = offeredAgents.length > 0 ? offeredAgents : AGENTS.filter((agent) => agent in probabilities)
  return agents
    .map((agent) => ({ agent, probability: asNumber(probabilities[agent]) ?? 0 }))
    .sort((left, right) => right.probability - left.probability)
}

export function decisionFromData(value: unknown): DecisionView | null {
  const data = asRecord(value)
  if (data === null) {
    return null
  }
  return {
    model: asText(data.model),
    agent: isAgent(data.agent) ? data.agent : null,
    agentProbability: asNumber(data.agent_probability),
    options: readOptions(data.probabilities, data.offered),
    guard: asNumber(data.guard),
    needsRewrite: asNumber(data.needs_rewrite),
    multiHop: asNumber(data.multi_hop),
    documentsFirst: asNumber(data.documents_first),
    fallbackUsed: data.fallback_used === true,
    fallbackReason: asText(data.fallback_reason),
    fallbackDetail: asText(data.fallback_detail),
    latencyMs: asNumber(data.latency_ms),
    requests: asNumber(data.requests) ?? 0,
  }
}

export function percent(value: number | null): string {
  return value === null ? 'no answer' : `${Math.round(value * 100)}%`
}

export function fallbackText(decision: DecisionView): string {
  if (!decision.fallbackUsed) {
    return 'not needed'
  }
  const reason = decision.fallbackReason === null ? 'unknown reason' : (FALLBACK_REASON_LABEL[decision.fallbackReason] ?? decision.fallbackReason)
  return decision.fallbackDetail === null ? reason : `${reason} (${decision.fallbackDetail})`
}
