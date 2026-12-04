export type TraceEventStatus = 'start' | 'end' | 'skipped'

export interface TracePayload {
  node: string
  status: TraceEventStatus
  data: Record<string, unknown>
  duration_ms: number | null
  parent_node: string | null
  run_id: string | null
  at_ms: number | null
}

export interface TraceRecord {
  seq: number
  payload: TracePayload
}

const STATUSES: ReadonlySet<string> = new Set(['start', 'end', 'skipped'])

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function optionalNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function optionalString(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

export function parseTracePayload(raw: unknown): TracePayload | null {
  if (!isRecord(raw) || typeof raw.node !== 'string' || typeof raw.status !== 'string' || !STATUSES.has(raw.status)) {
    return null
  }
  return {
    node: raw.node,
    status: raw.status as TraceEventStatus,
    data: isRecord(raw.data) ? raw.data : {},
    duration_ms: optionalNumber(raw.duration_ms),
    parent_node: optionalString(raw.parent_node),
    run_id: optionalString(raw.run_id),
    at_ms: optionalNumber(raw.at_ms),
  }
}

export function toTraceRecord(seq: number, raw: unknown): TraceRecord | null {
  const payload = parseTracePayload(raw)
  return payload === null ? null : { seq, payload }
}
