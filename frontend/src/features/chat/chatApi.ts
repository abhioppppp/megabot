import { deleteJson, getJson, postJson } from '@/lib/api'
import { postEventStream } from '@/lib/sse'

export interface Thread {
  id: string
  title: string
  created_at: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  created_at: string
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
  | { seq: number; type: 'message_saved'; payload: { message_id: string } }
  | { seq: number; type: 'error'; payload: ErrorPayload }
  | { seq: number; type: 'done'; payload: Record<string, never> }
  | { seq: number; type: 'trace'; payload: Record<string, unknown> }

const CHAT_EVENT_TYPES: ReadonlySet<string> = new Set(['token', 'message_saved', 'error', 'done', 'trace'])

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

export function deleteThread(threadId: string): Promise<void> {
  return deleteJson(`/threads/${threadId}`)
}

export async function listMessages(threadId: string): Promise<ChatMessage[]> {
  return (await getJson<MessageListResponse>(`/threads/${threadId}/messages`)).messages
}

export async function* streamChat(
  threadId: string,
  content: string,
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  for await (const message of postEventStream(`/threads/${threadId}/chat`, { content }, signal)) {
    const parsed: unknown = JSON.parse(message.data)
    if (isChatEvent(parsed)) {
      yield parsed
    }
  }
}
