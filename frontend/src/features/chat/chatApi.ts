import { deleteJson, getJson, patchJson, postJson, putJson } from '@/lib/api'
import { postEventStream } from '@/lib/sse'
import type { ChatMode } from '@/stores/chatOptionsStore'

export interface Thread {
  id: string
  title: string
  pinned_at: string | null
  created_at: string
}

export interface ThreadUpdate {
  title?: string
  pinned?: boolean
}

export interface Citation {
  n: number
  document_id: string
  filename: string
  page: number | null
  snippet: string
  chunk_id: number
  score: number
}

export type SqlValue = string | number | null

export interface SqlTableRef {
  table_name: string
  document_id: string
  label: string
}

export interface SqlResultExtra {
  kind: 'sql'
  sql: string
  explanation: string
  columns: string[]
  rows: SqlValue[][]
  row_count: number
  truncated: boolean
  tables_used: SqlTableRef[]
  elapsed_ms: number | null
  error: string | null
}

export type ChartKind = 'bar' | 'line' | 'pie'

export interface ChartPoint {
  label: string
  value: number
}

export interface ChartResult {
  type: 'chart'
  kind: ChartKind
  title: string
  x_label: string
  y_label: string
  data: ChartPoint[]
}

export interface WebLink {
  title: string
  url: string
}

export interface ToolResultExtra {
  kind: 'tool'
  tool: string
  chart: ChartResult | null
  links: WebLink[]
}

export type MessageFeedback = 'up' | 'down'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  citations: Citation[]
  extra: SqlResultExtra | null
  tool?: ToolResultExtra | null
  feedback?: MessageFeedback | null
  created_at: string
}

interface FeedbackResponse {
  message_id: string
  feedback: MessageFeedback | null
}

export interface RetrievalOptions {
  mode: ChatMode
  documentIds: string[] | null
}

export interface SourceChunk {
  chunk_id: number
  document_id: string
  filename: string
  page: number | null
  heading_path: string[]
  content: string
}

interface ThreadListResponse {
  threads: Thread[]
}

interface MessageListResponse {
  messages: ChatMessage[]
}

export interface ErrorPayload {
  code: string
  message: string
  reset_at?: string
}

export type ChatEvent =
  | { seq: number; type: 'token'; payload: { text: string } }
  | { seq: number; type: 'message_saved'; payload: {
        message_id: string
        citations?: Citation[]
        extra?: SqlResultExtra | null
        tool?: ToolResultExtra | null
      }
    }
  | { seq: number; type: 'error'; payload: ErrorPayload }
  | { seq: number; type: 'done'; payload: Record<string, never> }
  | { seq: number; type: 'trace'; payload: Record<string, unknown> }
  | { seq: number; type: 'answer_reset'; payload: { reason?: string } }

const CHAT_EVENT_TYPES: ReadonlySet<string> = new Set([
  'token',
  'message_saved',
  'error',
  'done',
  'trace',
  'answer_reset',
])

function isChatEvent(value: unknown): value is ChatEvent {
  if (value === null || typeof value !== 'object') {
    return false
  }
  const candidate = value as Record<string, unknown>
  return (
    typeof candidate.seq === 'number' &&
    typeof candidate.type === 'string' &&
    CHAT_EVENT_TYPES.has(candidate.type) &&
    candidate.payload !== null &&
    typeof candidate.payload === 'object'
  )
}

export async function listThreads(): Promise<Thread[]> {
  return (await getJson<ThreadListResponse>('/threads')).threads
}

export function createThread(): Promise<Thread> {
  return postJson<Thread>('/threads', {})
}

export function updateThread(threadId: string, update: ThreadUpdate): Promise<Thread> {
  return patchJson<Thread>(`/threads/${threadId}`, update)
}

export function deleteThread(threadId: string): Promise<void> {
  return deleteJson(`/threads/${threadId}`)
}

export async function listMessages(threadId: string): Promise<ChatMessage[]> {
  return (await getJson<MessageListResponse>(`/threads/${threadId}/messages`)).messages
}

export function getSourceChunk(documentId: string, chunkId: number): Promise<SourceChunk> {
  return getJson<SourceChunk>(`/documents/${documentId}/chunks/${chunkId}`)
}

function retrievalBody(options: RetrievalOptions): Record<string, unknown> {
  if (options.mode === 'documents') {
    return { mode: options.mode, document_ids: options.documentIds }
  }
  return { mode: options.mode }
}

async function* streamEvents(path: string, body: Record<string, unknown>, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  for await (const message of postEventStream(path, body, signal)) {
    const parsed: unknown = JSON.parse(message.data)
    if (isChatEvent(parsed)) {
      yield parsed
    }
  }
}

export function streamChat(
  threadId: string,
  content: string,
  options: RetrievalOptions,
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  return streamEvents(`/threads/${threadId}/chat`, { content, ...retrievalBody(options) }, signal)
}

export function streamRegenerate(threadId: string, options: RetrievalOptions, signal: AbortSignal): AsyncGenerator<ChatEvent> {
  return streamEvents(`/threads/${threadId}/regenerate`, retrievalBody(options), signal)
}

export async function setMessageFeedback(
  threadId: string,
  messageId: string,
  value: MessageFeedback | null,
): Promise<MessageFeedback | null> {
  const response = await putJson<FeedbackResponse>(`/threads/${threadId}/messages/${messageId}/feedback`, { value })
  return response.feedback
}
