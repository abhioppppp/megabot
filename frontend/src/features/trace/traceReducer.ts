import type { TraceRecord } from '@/features/trace/traceTypes'

export type RunSource = 'live' | 'history'

export interface RunTrace {
  runId: string
  records: TraceRecord[]
  live: boolean
  source: RunSource
}

export interface TraceState {
  runs: Record<string, RunTrace>
}

export type TraceAction =
  | { type: 'run_started'; runId: string }
  | { type: 'events_received'; runId: string; records: TraceRecord[] }
  | { type: 'run_finished'; runId: string }
  | { type: 'history_loaded'; runId: string; records: TraceRecord[] }

export const EMPTY_TRACE_STATE: TraceState = { runs: {} }

export function mergeRecords(existing: TraceRecord[], incoming: TraceRecord[]): TraceRecord[] {
  if (incoming.length === 0) {
    return existing
  }
  const bySeq = new Map<number, TraceRecord>()
  for (const record of existing) {
    bySeq.set(record.seq, record)
  }
  for (const record of incoming) {
    bySeq.set(record.seq, record)
  }
  return [...bySeq.values()].sort((left, right) => left.seq - right.seq)
}

function emptyRun(runId: string, source: RunSource): RunTrace {
  return { runId, records: [], live: source === 'live', source }
}

function withRun(state: TraceState, run: RunTrace): TraceState {
  return { runs: { ...state.runs, [run.runId]: run } }
}

export function traceReducer(state: TraceState, action: TraceAction): TraceState {
  const current = state.runs[action.runId]
  switch (action.type) {
    case 'run_started':
      return withRun(state, current === undefined ? emptyRun(action.runId, 'live') : { ...current, live: true, source: 'live' })
    case 'events_received': {
      const run = current ?? emptyRun(action.runId, 'live')
      return withRun(state, { ...run, records: mergeRecords(run.records, action.records) })
    }
    case 'run_finished':
      return current === undefined ? state : withRun(state, { ...current, live: false })
    case 'history_loaded':
      if (current?.live === true) {
        return state
      }
      return withRun(state, { runId: action.runId, records: mergeRecords([], action.records), live: false, source: 'history' })
  }
}
