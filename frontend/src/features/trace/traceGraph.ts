import { readPlan, type PlanPart, type PlanView } from '@/features/trace/planView'
import type { RunStatus, TraceStep } from '@/features/trace/traceSteps'

export type CoreNodeId = 'planner' | 'rag_node' | 'sql_node' | 'tool_node' | 'chat_node' | 'synthesize'
export type SafeguardNodeId = 'cache' | 'critic' | 'guard'
export type GraphNodeId = CoreNodeId | SafeguardNodeId
export type RouteTone = 'planner' | 'documents' | 'data' | 'tool' | 'chat' | 'synthesis'
export type GraphNodeState = 'idle' | 'running' | 'done' | 'error' | 'skipped' | 'not_taken'
export type GraphEdgeState = 'idle' | 'taken' | 'active'

export interface GraphNodeSpec {
  id: GraphNodeId
  label: string
  tone: RouteTone
}

export interface GraphEdgeSpec {
  id: string
  source: GraphNodeId
  target: GraphNodeId
}

export interface GraphNodeView extends GraphNodeSpec {
  state: GraphNodeState
  durationMs: number | null
  detail: string | null
  reason: string | null
}

export const GRAPH_NODES: readonly (GraphNodeSpec & { id: CoreNodeId })[] = [
  { id: 'planner', label: 'Planner', tone: 'planner' },
  { id: 'rag_node', label: 'RAG', tone: 'documents' },
  { id: 'sql_node', label: 'SQL', tone: 'data' },
  { id: 'tool_node', label: 'Tool', tone: 'tool' },
  { id: 'chat_node', label: 'Chat', tone: 'chat' },
  { id: 'synthesize', label: 'Synth', tone: 'synthesis' },
]

function edge(source: GraphNodeId, target: GraphNodeId): GraphEdgeSpec {
  return { id: `${source}->${target}`, source, target }
}

export const GRAPH_EDGES: readonly GraphEdgeSpec[] = [
  edge('planner', 'rag_node'),
  edge('planner', 'sql_node'),
  edge('planner', 'tool_node'),
  edge('planner', 'chat_node'),
  edge('planner', 'synthesize'),
  edge('rag_node', 'sql_node'),
  edge('rag_node', 'chat_node'),
  edge('rag_node', 'synthesize'),
  edge('tool_node', 'chat_node'),
  edge('tool_node', 'synthesize'),
  edge('sql_node', 'synthesize'),
  edge('chat_node', 'synthesize'),
]

export const SAFEGUARD_NODES: readonly (GraphNodeSpec & { id: SafeguardNodeId })[] = [
  { id: 'cache', label: 'Cache', tone: 'synthesis' },
  { id: 'critic', label: 'Critic', tone: 'documents' },
  { id: 'guard', label: 'Guard', tone: 'synthesis' },
]

export const SAFEGUARD_STEPS: Record<SafeguardNodeId, readonly string[]> = {
  cache: ['cache_hit', 'cache_miss'],
  critic: ['critic_verdict', 'critic_retry'],
  guard: ['guard_applied'],
}

export const SAFEGUARD_EDGES: readonly GraphEdgeSpec[] = [
  edge('cache', 'planner'),
  edge('rag_node', 'critic'),
  edge('sql_node', 'critic'),
  edge('synthesize', 'guard'),
]

export const PART_NODES: Record<PlanPart, GraphNodeId> = { documents: 'rag_node', data: 'sql_node', tool: 'tool_node' }

const GRAPH_NODE_IDS: ReadonlySet<string> = new Set(GRAPH_NODES.map((node) => node.id))

export function isGraphNode(node: string): node is GraphNodeId {
  return GRAPH_NODE_IDS.has(node)
}

function plannedNodes(plan: PlanView | null): Set<GraphNodeId> | null {
  if (plan === null) {
    return null
  }
  const planned = new Set<GraphNodeId>(['planner', 'synthesize'])
  if (plan.route === 'refused') {
    return planned
  }
  if (plan.parts.length === 0) {
    planned.add('chat_node')
  }
  for (const part of plan.parts) {
    planned.add(PART_NODES[part])
  }
  if (plan.parts.includes('tool') && plan.toolName === null) {
    planned.add('chat_node')
  }
  return planned
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

function ragDetail(sources: number, graphSources: unknown): string {
  const graph = typeof graphSources === 'number' && graphSources > 0 ? ` · ${graphSources} graph` : ''
  return `${plural(sources, 'chunk')}${graph}`
}

function nodeDetail(id: CoreNodeId, step: TraceStep): string | null {
  const output = step.output
  switch (id) {
    case 'planner':
      return typeof output.route === 'string' ? output.route : null
    case 'rag_node':
      return Array.isArray(output.sources) ? ragDetail(output.sources.length, output.graph_sources) : null
    case 'sql_node':
      return typeof output.rows === 'number' ? plural(output.rows, 'row') : null
    case 'tool_node':
      if (output.no_match === true) return 'no match'
      return typeof output.tool === 'string' ? output.tool : null
    case 'chat_node':
      return typeof output.characters === 'number' ? plural(output.characters, 'char') : null
    case 'synthesize':
      if (output.refused === true) return 'refused'
      return typeof output.citations === 'number' ? plural(output.citations, 'citation') : null
  }
}

function stepState(step: TraceStep): GraphNodeState {
  if (step.status === 'running') return 'running'
  if (step.status === 'error' || step.status === 'incomplete') return 'error'
  return 'done'
}

function emptyState(
  id: GraphNodeId,
  skipped: TraceStep | undefined,
  runStatus: RunStatus,
  planned: Set<GraphNodeId> | null,
): GraphNodeState {
  if (skipped !== undefined) return 'skipped'
  if (runStatus !== 'running') return 'not_taken'
  if (planned !== null && !planned.has(id)) return 'not_taken'
  return 'idle'
}

function coreNodeViews(steps: TraceStep[], runStatus: RunStatus): GraphNodeView[] {
  const planned = plannedNodes(readPlan(steps))
  return GRAPH_NODES.map((spec) => {
    const nodeSteps = steps.filter((step) => step.node === spec.id && step.status !== 'skipped')
    const skipped = steps.find((step) => step.node === spec.id && step.status === 'skipped')
    const running = nodeSteps.find((step) => step.status === 'running')
    const latest = running ?? nodeSteps.at(-1)
    if (latest === undefined) {
      const reason = typeof skipped?.output.reason === 'string' ? skipped.output.reason : null
      return { ...spec, state: emptyState(spec.id, skipped, runStatus, planned), durationMs: null, detail: null, reason }
    }
    const error = typeof latest.output.error === 'string' ? latest.output.error : null
    const reason = latest.status === 'incomplete' ? 'The run ended before this step finished.' : error
    return { ...spec, state: stepState(latest), durationMs: latest.durationMs, detail: nodeDetail(spec.id, latest), reason }
  })
}

export function safeguardSteps(steps: TraceStep[], id: SafeguardNodeId): TraceStep[] {
  return steps.filter((step) => SAFEGUARD_STEPS[id].includes(step.node))
}

function cacheDetail(found: TraceStep[]): string | null {
  const hit = found.find((step) => step.node === 'cache_hit')
  if (hit === undefined) return 'miss'
  return hit.output.match === 'semantic' ? 'semantic hit' : 'hit'
}

function criticDetail(found: TraceStep[]): string | null {
  const retries = found.filter((step) => step.node === 'critic_retry').length
  if (retries > 0) return retries === 1 ? '1 retry' : `${retries} retries`
  const verdict = found.findLast((step) => step.node === 'critic_verdict')
  if (verdict === undefined) return null
  if (typeof verdict.output.skipped === 'string') return 'skipped'
  return verdict.output.grounded === true ? 'grounded' : 'not grounded'
}

function guardDetail(found: TraceStep[]): string | null {
  const latest = found.at(-1)
  if (latest === undefined) return null
  if (latest.output.blocked === true) return 'blocked'
  const scrubbed = latest.output.scrubbed
  const total = scrubbed !== null && typeof scrubbed === 'object' ? Object.values(scrubbed).reduce<number>((sum, value) => sum + (typeof value === 'number' ? value : 0), 0) : 0
  return total > 0 ? `${total} scrubbed` : null
}

const SAFEGUARD_DETAIL: Record<SafeguardNodeId, (found: TraceStep[]) => string | null> = {
  cache: cacheDetail,
  critic: criticDetail,
  guard: guardDetail,
}

function safeguardViews(steps: TraceStep[]): GraphNodeView[] {
  return SAFEGUARD_NODES.flatMap((spec) => {
    const found = safeguardSteps(steps, spec.id)
    const latest = found.find((step) => step.status === 'running') ?? found.at(-1)
    if (latest === undefined) return []
    const error = typeof latest.output.error === 'string' ? latest.output.error : null
    return [{ ...spec, state: stepState(latest), durationMs: latest.durationMs, detail: SAFEGUARD_DETAIL[spec.id](found), reason: error }]
  })
}

export function graphNodeViews(steps: TraceStep[], runStatus: RunStatus): GraphNodeView[] {
  return [...coreNodeViews(steps, runStatus), ...safeguardViews(steps)]
}

function inferredParent(step: TraceStep, plan: PlanView | null): GraphNodeId {
  if (step.node === 'sql_node' && plan?.route === 'hybrid' && plan.documentsFirst) {
    return 'rag_node'
  }
  return 'planner'
}

function synthesisInputs(step: TraceStep, steps: TraceStep[]): GraphNodeId[] {
  const declared = step.input.inputs
  if (Array.isArray(declared)) {
    return declared.filter((item): item is GraphNodeId => typeof item === 'string' && isGraphNode(item))
  }
  const ran = steps
    .filter((candidate) => candidate.status !== 'skipped' && isGraphNode(candidate.node))
    .map((candidate) => candidate.node as GraphNodeId)
  const parts = ran.filter((node) => node !== 'planner' && node !== 'synthesize')
  return parts.length > 0 ? [...new Set(parts)] : ['planner']
}

function incomingSources(step: TraceStep, steps: TraceStep[], plan: PlanView | null): GraphNodeId[] {
  if (step.node === 'synthesize') {
    return synthesisInputs(step, steps)
  }
  if (step.parent !== null && isGraphNode(step.parent)) {
    return [step.parent]
  }
  return [inferredParent(step, plan)]
}

function safeguardEdgeStates(steps: TraceStep[]): Record<string, GraphEdgeState> {
  const states: Record<string, GraphEdgeState> = {}
  const ran = (node: string) => steps.some((step) => step.node === node && step.status !== 'skipped')
  if (ran('cache_miss') && ran('planner')) states['cache->planner'] = 'taken'
  for (const step of safeguardSteps(steps, 'critic')) {
    if (step.parent === 'rag_node' || step.parent === 'sql_node') {
      states[`${step.parent}->critic`] = step.status === 'running' ? 'active' : 'taken'
    }
  }
  if (ran('guard_applied')) states['synthesize->guard'] = 'taken'
  return states
}

function criticParents(steps: TraceStep[]): Set<string> {
  return new Set(safeguardSteps(steps, 'critic').flatMap((step) => (step.parent === null ? [] : [step.parent])))
}

export function visibleEdges(steps: TraceStep[]): GraphEdgeSpec[] {
  const present = new Set(safeguardViews(steps).map((view) => view.id))
  const parents = criticParents(steps)
  const shown = SAFEGUARD_EDGES.filter((spec) =>
    spec.target === 'critic' ? parents.has(spec.source) : present.has(spec.source) || present.has(spec.target),
  )
  return [...GRAPH_EDGES, ...shown]
}

export function graphEdgeStates(steps: TraceStep[]): Record<string, GraphEdgeState> {
  const plan = readPlan(steps)
  const states: Record<string, GraphEdgeState> = Object.fromEntries(visibleEdges(steps).map((spec) => [spec.id, 'idle']))
  for (const step of steps) {
    if (step.status === 'skipped' || !isGraphNode(step.node) || step.node === 'planner') {
      continue
    }
    for (const source of incomingSources(step, steps, plan)) {
      const id = `${source}->${step.node}`
      if (id in states) {
        states[id] = step.status === 'running' ? 'active' : 'taken'
      }
    }
  }
  return { ...states, ...safeguardEdgeStates(steps) }
}
