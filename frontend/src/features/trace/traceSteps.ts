import type { RunTrace } from '@/features/trace/traceReducer'
import type { TraceRecord } from '@/features/trace/traceTypes'

export type StepStatus = 'running' | 'done' | 'error' | 'skipped' | 'incomplete'
export type RunStatus = 'running' | 'done' | 'error' | 'cancelled' | 'incomplete'

export interface TraceStep {
  id: string
  node: string
  parent: string | null
  status: StepStatus
  seq: number
  startedAt: number | null
  endedAt: number | null
  durationMs: number | null
  input: Record<string, unknown>
  output: Record<string, unknown>
}

export const RUN_SUMMARY_NODE = 'run_summary'
export const LLM_CALL_NODE = 'llm_call'

function hasError(node: string, output: Record<string, unknown>): boolean {
  if (node === LLM_CALL_NODE) {
    return output.ok === false
  }
  if (node === RUN_SUMMARY_NODE) {
    return output.status === 'error'
  }
  return typeof output.error === 'string' && output.error !== ''
}

function startFromEnd(record: TraceRecord): number | null {
  const { at_ms: at, duration_ms: duration } = record.payload
  if (at === null) {
    return null
  }
  return duration === null ? at : Math.max(0, at - duration)
}

function stepFromEnd(record: TraceRecord): TraceStep {
  const { payload } = record
  return {
    id: `${payload.node}-${record.seq}`,
    node: payload.node,
    parent: payload.parent_node,
    status: hasError(payload.node, payload.data) ? 'error' : 'done',
    seq: record.seq,
    startedAt: startFromEnd(record),
    endedAt: payload.at_ms,
    durationMs: payload.duration_ms,
    input: {},
    output: payload.data,
  }
}

function openStep(record: TraceRecord): TraceStep {
  const { payload } = record
  return {
    id: `${payload.node}-${record.seq}`,
    node: payload.node,
    parent: payload.parent_node,
    status: 'running',
    seq: record.seq,
    startedAt: payload.at_ms,
    endedAt: null,
    durationMs: null,
    input: payload.data,
    output: {},
  }
}

function skippedStep(record: TraceRecord): TraceStep {
  return { ...stepFromEnd(record), status: 'skipped', durationMs: null }
}

function closeStep(step: TraceStep, record: TraceRecord): TraceStep {
  const { payload } = record
  return {
    ...step,
    parent: step.parent ?? payload.parent_node,
    status: hasError(payload.node, payload.data) ? 'error' : 'done',
    endedAt: payload.at_ms,
    durationMs: payload.duration_ms,
    output: payload.data,
  }
}

export function deriveSteps(records: TraceRecord[], live: boolean): TraceStep[] {
  const steps: TraceStep[] = []
  const open = new Map<string, number[]>()
  for (const record of records) {
    const { node, status } = record.payload
    if (status === 'start') {
      open.set(node, [...(open.get(node) ?? []), steps.length])
      steps.push(openStep(record))
      continue
    }
    if (status === 'skipped') {
      steps.push(skippedStep(record))
      continue
    }
    const pending = open.get(node) ?? []
    const index = pending.pop()
    const opened = index === undefined ? undefined : steps[index]
    if (index === undefined || opened === undefined) {
      steps.push(stepFromEnd(record))
      continue
    }
    steps[index] = closeStep(opened, record)
  }
  const finished = !live || steps.some((step) => step.node === RUN_SUMMARY_NODE)
  return finished ? steps.map((step) => (step.status === 'running' ? { ...step, status: 'incomplete' } : step)) : steps
}

export function runSummaryStep(steps: TraceStep[]): TraceStep | undefined {
  return steps.find((step) => step.node === RUN_SUMMARY_NODE)
}

export function deriveRunStatus(steps: TraceStep[], live: boolean): RunStatus {
  const summary = runSummaryStep(steps)
  if (summary !== undefined) {
    const status = summary.output.status
    if (status === 'error') return 'error'
    if (status === 'cancelled') return 'cancelled'
    return 'done'
  }
  if (live) {
    return 'running'
  }
  return steps.some((step) => step.status === 'incomplete') ? 'incomplete' : 'done'
}

export function runDurationMs(steps: TraceStep[]): number | null {
  const summary = runSummaryStep(steps)
  const fromSummary = summary?.output.duration_ms
  if (typeof fromSummary === 'number') {
    return fromSummary
  }
  const ends = steps.flatMap((step) => [step.endedAt, step.startedAt]).filter((value): value is number => value !== null)
  if (ends.length > 0) {
    return Math.max(...ends)
  }
  const estimate = sequentialEstimate(steps)
  return estimate > 0 ? estimate : null
}

const SEQUENTIAL_NODES: readonly string[] = ['planner', 'synthesize']
const PARALLEL_NODES: readonly string[] = ['rag_node', 'sql_node', 'tool_node', 'chat_node']

function longestDuration(steps: TraceStep[], nodes: readonly string[]): number {
  return Math.max(0, ...steps.filter((step) => nodes.includes(step.node)).map((step) => step.durationMs ?? 0))
}

function sequentialEstimate(steps: TraceStep[]): number {
  const hasGraphNodes = steps.some((step) => SEQUENTIAL_NODES.includes(step.node) || PARALLEL_NODES.includes(step.node))
  if (!hasGraphNodes) {
    return steps
      .filter((step) => step.node !== LLM_CALL_NODE && step.node !== RUN_SUMMARY_NODE)
      .reduce((total, step) => total + (step.durationMs ?? 0), 0)
  }
  const sequential = steps
    .filter((step) => SEQUENTIAL_NODES.includes(step.node))
    .reduce((total, step) => total + (step.durationMs ?? 0), 0)
  return sequential + longestDuration(steps, PARALLEL_NODES)
}

const stepCache = new WeakMap<TraceRecord[], { live: boolean; steps: TraceStep[] }>()

export function stepsForRun(run: RunTrace): TraceStep[] {
  const cached = stepCache.get(run.records)
  if (cached !== undefined && cached.live === run.live) {
    return cached.steps
  }
  const steps = deriveSteps(run.records, run.live)
  stepCache.set(run.records, { live: run.live, steps })
  return steps
}
