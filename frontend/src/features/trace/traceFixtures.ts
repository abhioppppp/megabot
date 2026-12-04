import type { TraceEventStatus, TraceRecord } from '@/features/trace/traceTypes'

interface EventOptions {
  data?: Record<string, unknown>
  duration?: number | null
  parent?: string | null
  at?: number | null
  runId?: string
}

export function traceEvent(seq: number, node: string, status: TraceEventStatus, options: EventOptions = {}): TraceRecord {
  return {
    seq,
    payload: {
      node,
      status,
      data: options.data ?? {},
      duration_ms: options.duration ?? null,
      parent_node: options.parent ?? null,
      run_id: options.runId ?? 'run-1',
      at_ms: options.at === undefined ? seq * 10 : options.at,
    },
  }
}

export function planData(route: string, extra: Record<string, unknown> = {}): Record<string, unknown> {
  const { plan, ...rest } = extra
  return {
    mode: 'auto',
    source: 'planner',
    dropped: [],
    fallback_used: false,
    plan: { route, combine: [], documents_first: false, tool_call: null, rewritten_query: '', intent: 'question', reason: `Use ${route}.`, safe: true, ...(plan as Record<string, unknown> | undefined) },
    ...rest,
  }
}

export function hybridRun(): TraceRecord[] {
  return [
    traceEvent(1, 'planner', 'start', { data: { mode: 'auto' }, at: 0 }),
    traceEvent(2, 'planner', 'end', { data: { route: 'hybrid' }, duration: 400, at: 400 }),
    traceEvent(3, 'plan', 'end', {
      parent: 'planner',
      data: planData('hybrid', {
        plan: { combine: ['documents', 'data'] },
        dropped: [{ part: 'tool', reason: 'there is no tool named send_email' }],
      }),
    }),
    traceEvent(4, 'tool_node', 'skipped', { parent: 'planner', data: { part: 'tool', reason: 'there is no tool named send_email' } }),
    traceEvent(5, 'rag_node', 'start', { parent: 'planner', at: 410 }),
    traceEvent(6, 'sql_node', 'start', { parent: 'planner', at: 412 }),
    traceEvent(7, 'llm_call', 'end', { parent: 'sql_node', duration: 300, at: 900, data: { kind: 'chat', requests: 2, retries: 1, prompt_tokens: 100, completion_tokens: 20, ok: true } }),
    traceEvent(8, 'rag_node', 'end', { parent: 'planner', duration: 500, at: 910, data: { sources: [{ n: 1 }, { n: 2 }] } }),
    traceEvent(9, 'sql_node', 'end', { parent: 'planner', duration: 600, at: 1012, data: { rows: 1 } }),
    traceEvent(10, 'synthesize', 'start', { parent: 'sql_node', at: 1020, data: { inputs: ['rag_node', 'sql_node'] } }),
    traceEvent(11, 'llm_call', 'end', { parent: 'synthesize', duration: 700, at: 1720, data: { kind: 'stream', requests: 1, retries: 0, prompt_tokens: 300, completion_tokens: 80, ok: true } }),
    traceEvent(12, 'synthesize', 'end', { parent: 'sql_node', duration: 710, at: 1730, data: { citations: 2 } }),
    traceEvent(13, 'run_summary', 'end', {
      duration: 1740,
      at: 1740,
      data: { requests: 4, llm_calls: 3, prompt_tokens: 450, completion_tokens: 110, total_tokens: 560, duration_ms: 1740, route: 'hybrid', status: 'ok', quota_remaining: 41 },
    }),
  ]
}
