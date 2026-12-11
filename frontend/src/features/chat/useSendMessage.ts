import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { useNavigate } from 'react-router'

import {
  createThread,
  streamChat,
  streamRegenerate,
  type ChatEvent,
  type ChatMessage,
  type Citation,
  type RetrievalOptions,
  type Thread,
} from '@/features/chat/chatApi'
import { threadKeys } from '@/features/chat/queries'
import { toTraceRecord } from '@/features/trace/traceTypes'
import { revealDockedTracePanel } from '@/features/trace/useRunTrace'
import { ApiError } from '@/lib/api'
import { useChatStreamStore, type ChatStreamError } from '@/stores/chatStreamStore'
import { useTraceStore } from '@/stores/traceStore'

const CONNECTION_LOST: ChatStreamError = {
  code: 'connection_lost',
  message: 'The connection closed before the reply finished.',
  resetAt: null,
}

const STOP_SETTLE_MS = 600

function wait(milliseconds: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, milliseconds))
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

function toStreamError(error: unknown): ChatStreamError {
  if (error instanceof ApiError) {
    return { code: `http_${error.status}`, message: error.message, resetAt: null }
  }
  if (error instanceof Error) {
    return { code: 'request_failed', message: `Could not reach the server: ${error.message}`, resetAt: null }
  }
  return { code: 'request_failed', message: 'Could not reach the server.', resetAt: null }
}

function recordLiveTrace(seq: number, payload: unknown): void {
  const record = toTraceRecord(seq, payload)
  const runId = record?.payload.run_id ?? null
  if (record === null || runId === null) {
    return
  }
  const traces = useTraceStore.getState()
  if (traces.liveRunId !== runId) {
    traces.startLiveRun(runId)
    useChatStreamStore.getState().setRunId(runId)
    revealDockedTracePanel()
  }
  traces.receive(runId, [record])
}

function rememberSavedReply(messageId: string, citations: Citation[]): void {
  const runId = useChatStreamStore.getState().runId
  if (runId === null) {
    return
  }
  const traces = useTraceStore.getState()
  traces.setCitations(runId, citations)
  traces.linkMessage(messageId, runId)
}

function applyEvent(event: ChatEvent): boolean {
  const store = useChatStreamStore.getState()
  if (event.type === 'token') {
    store.appendToken(event.payload.text)
  } else if (event.type === 'answer_reset') {
    store.resetAnswer()
  } else if (event.type === 'trace') {
    recordLiveTrace(event.seq, event.payload)
  } else if (event.type === 'message_saved') {
    store.setSaved(event.payload.citations ?? [], event.payload.extra ?? null, event.payload.tool ?? null)
    rememberSavedReply(event.payload.message_id, event.payload.citations ?? [])
  } else if (event.type === 'error') {
    store.fail({
      code: event.payload.code,
      message: event.payload.message,
      resetAt: event.payload.reset_at ?? null,
    })
  }
  return event.type === 'done'
}

async function consumeStream(events: AsyncGenerator<ChatEvent>): Promise<void> {
  let sawDone = false
  for await (const event of events) {
    sawDone = applyEvent(event) || sawDone
  }
  if (!sawDone) {
    useChatStreamStore.getState().fail(CONNECTION_LOST)
  }
}

async function refreshAfterTurn(queryClient: QueryClient, threadId: string): Promise<void> {
  await Promise.allSettled([
    queryClient.invalidateQueries({ queryKey: threadKeys.messages(threadId) }),
    queryClient.invalidateQueries({ queryKey: threadKeys.all, exact: true }),
    queryClient.invalidateQueries({ queryKey: ['quota'] }),
  ])
}

function rememberNewThread(queryClient: QueryClient, thread: Thread): void {
  queryClient.setQueryData<Thread[]>(threadKeys.all, (threads) => [thread, ...(threads ?? [])])
  queryClient.setQueryData(threadKeys.messages(thread.id), [])
}

async function settleTurn(queryClient: QueryClient, controller: AbortController, threadId: string | undefined) {
  if (controller.signal.aborted) {
    await wait(STOP_SETTLE_MS)
  }
  useChatStreamStore.getState().finish()
  useTraceStore.getState().finishLiveRun()
  if (threadId !== undefined) {
    await refreshAfterTurn(queryClient, threadId)
  }
}

function failUnlessAborted(error: unknown) {
  if (!isAbortError(error)) {
    useChatStreamStore.getState().fail(toStreamError(error))
  }
}

export function findLastQuestion(messages: readonly ChatMessage[]): number {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index]?.role === 'user') {
      return index
    }
  }
  return -1
}

export function useSendMessage(threadId: string | undefined) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  return useCallback(
    async (content: string, options: RetrievalOptions) => {
      const store = useChatStreamStore.getState()
      if (store.status === 'streaming') {
        return
      }
      const controller = store.begin(threadId ?? null, content)
      let targetId = threadId
      try {
        if (targetId === undefined) {
          const thread = await createThread()
          targetId = thread.id
          rememberNewThread(queryClient, thread)
          store.attachThread(thread.id)
          navigate(`/c/${thread.id}`)
        }
        await consumeStream(streamChat(targetId, content, options, controller.signal))
      } catch (error) {
        failUnlessAborted(error)
      } finally {
        await settleTurn(queryClient, controller, targetId)
      }
    },
    [threadId, queryClient, navigate],
  )
}

export function useRegenerate(threadId: string | undefined) {
  const queryClient = useQueryClient()

  return useCallback(
    async (options: RetrievalOptions) => {
      const store = useChatStreamStore.getState()
      if (threadId === undefined || store.status === 'streaming') {
        return
      }
      const key = threadKeys.messages(threadId)
      await queryClient.cancelQueries({ queryKey: key })
      const saved = queryClient.getQueryData<ChatMessage[]>(key) ?? []
      const questionIndex = findLastQuestion(saved)
      const question = saved[questionIndex]
      if (question === undefined) {
        return
      }
      useTraceStore.getState().forgetRun(question.id)
      queryClient.setQueryData<ChatMessage[]>(key, saved.slice(0, questionIndex))
      const controller = store.begin(threadId, question.content)
      try {
        await consumeStream(streamRegenerate(threadId, options, controller.signal))
      } catch (error) {
        failUnlessAborted(error)
      } finally {
        await settleTurn(queryClient, controller, threadId)
      }
    },
    [threadId, queryClient],
  )
}
