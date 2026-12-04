import { getJson } from '@/lib/api'
import { toTraceRecord, type TraceRecord } from '@/features/trace/traceTypes'

interface StoredTraceEvent {
  seq: number
  type: string
  payload: unknown
  created_at: string
}

interface TraceListResponse {
  run_id: string
  message_id: string
  events: StoredTraceEvent[]
}

export interface StoredTrace {
  runId: string
  messageId: string
  records: TraceRecord[]
}

export function storedTraceToRecords(events: StoredTraceEvent[]): TraceRecord[] {
  return events.flatMap((event) => {
    if (event.type !== 'trace') {
      return []
    }
    const record = toTraceRecord(event.seq, event.payload)
    return record === null ? [] : [record]
  })
}

export async function fetchStoredTrace(threadId: string, messageId: string): Promise<StoredTrace> {
  const query = new URLSearchParams({ message_id: messageId })
  const response = await getJson<TraceListResponse>(`/threads/${threadId}/traces?${query.toString()}`)
  return { runId: response.run_id, messageId: response.message_id, records: storedTraceToRecords(response.events) }
}

export const traceKeys = {
  stored: (threadId: string, messageId: string) => ['trace', threadId, messageId] as const,
}
