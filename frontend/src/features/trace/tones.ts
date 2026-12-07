import type { RouteTone } from '@/features/trace/traceGraph'
import type { PlanPart, PlanRoute } from '@/features/trace/planView'

export const TONE_TEXT: Record<RouteTone, string> = {
  planner: 'text-route-planner',
  documents: 'text-route-documents',
  data: 'text-route-data',
  tool: 'text-route-tool',
  chat: 'text-route-chat',
  synthesis: 'text-route-synthesis',
}

export const TONE_CHIP: Record<RouteTone, string> = {
  planner: 'border-route-planner/40 bg-route-planner/10 text-route-planner',
  documents: 'border-route-documents/40 bg-route-documents/10 text-route-documents',
  data: 'border-route-data/40 bg-route-data/10 text-route-data',
  tool: 'border-route-tool/40 bg-route-tool/10 text-route-tool',
  chat: 'border-route-chat/40 bg-route-chat/10 text-route-chat',
  synthesis: 'border-route-synthesis/30 bg-route-synthesis/10 text-route-synthesis',
}

export const TONE_FILL: Record<RouteTone, string> = {
  planner: 'bg-route-planner',
  documents: 'bg-route-documents',
  data: 'bg-route-data',
  tool: 'bg-route-tool',
  chat: 'bg-route-chat',
  synthesis: 'bg-route-synthesis',
}

export const TONE_COLOR: Record<RouteTone, string> = {
  planner: 'var(--route-planner)',
  documents: 'var(--route-documents)',
  data: 'var(--route-data)',
  tool: 'var(--route-tool)',
  chat: 'var(--route-chat)',
  synthesis: 'var(--route-synthesis)',
}

export const PART_TONE: Record<PlanPart, RouteTone> = { documents: 'documents', data: 'data', tool: 'tool' }

export const PART_LABEL: Record<PlanPart, string> = { documents: 'Documents', data: 'Data', tool: 'Tool' }

export const ROUTE_LABEL: Record<PlanRoute, string> = {
  chat: 'Chat',
  rag: 'Documents',
  sql: 'Data',
  hybrid: 'Hybrid',
  tool: 'Tool',
  refused: 'Refused',
}

export const ROUTE_STYLE: Record<PlanRoute, string> = {
  chat: TONE_CHIP.chat,
  rag: TONE_CHIP.documents,
  sql: TONE_CHIP.data,
  tool: TONE_CHIP.tool,
  hybrid: 'border-violet-soft/40 bg-gradient-to-r from-route-documents/15 via-violet/15 to-route-data/15 text-violet-soft',
  refused: 'border-destructive/40 bg-destructive/10 text-destructive',
}

export const NODE_LABELS: Record<string, string> = {
  planner: 'Planner',
  plan: 'Plan',
  rag_node: 'RAG agent',
  sql_node: 'SQL agent',
  tool_node: 'Tool',
  chat_node: 'Chat',
  synthesize: 'Synthesis',
  retrieval: 'Retrieval',
  rerank: 'Rerank',
  grade: 'Grade passages',
  context: 'Build context',
  generation: 'Generate answer',
  schema_linked: 'Schema linking',
  sql_generated: 'SQL',
  sql_repair: 'SQL repair',
  sql_validated: 'SQL validation',
  sql_executed: 'SQL execution',
  answer: 'Summarise result',
  llm_call: 'LLM call',
  run_summary: 'Run summary',
  cache_hit: 'Cache hit',
  cache_miss: 'Cache miss',
  critic_verdict: 'Critic verdict',
  critic_retry: 'Critic retry',
  guard_applied: 'Output guard',
  summary_memory: 'Summary memory',
}

export const NODE_TONE: Record<string, RouteTone> = {
  planner: 'planner',
  plan: 'planner',
  rag_node: 'documents',
  retrieval: 'documents',
  rerank: 'documents',
  grade: 'documents',
  context: 'documents',
  generation: 'documents',
  sql_node: 'data',
  schema_linked: 'data',
  sql_generated: 'data',
  sql_repair: 'data',
  sql_validated: 'data',
  sql_executed: 'data',
  answer: 'data',
  tool_node: 'tool',
  chat_node: 'chat',
  synthesize: 'synthesis',
  llm_call: 'synthesis',
  run_summary: 'synthesis',
  cache_hit: 'synthesis',
  cache_miss: 'synthesis',
  critic_verdict: 'documents',
  critic_retry: 'documents',
  guard_applied: 'synthesis',
  summary_memory: 'chat',
}

export function nodeLabel(node: string): string {
  return NODE_LABELS[node] ?? node.replace(/_/g, ' ')
}

export function nodeTone(node: string): RouteTone {
  return NODE_TONE[node] ?? 'synthesis'
}
