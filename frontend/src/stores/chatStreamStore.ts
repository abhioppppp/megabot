import { create } from 'zustand'

import type { Citation, SqlResultExtra, ToolResultExtra } from '@/features/chat/chatApi'

export interface ChatStreamError {
  code: string
  message: string
  resetAt: string | null
}

export type StreamStatus = 'idle' | 'streaming' | 'finished'

interface ChatStreamState {
  threadId: string | null
  runId: string | null
  pendingUserText: string | null
  assistantText: string
  citations: Citation[]
  extra: SqlResultExtra | null
  tool: ToolResultExtra | null
  status: StreamStatus
  error: ChatStreamError | null
  failedQuestion: string | null
  failedRunId: string | null
  controller: AbortController | null
  finishedAt: number
  begin: (threadId: string | null, userText: string) => AbortController
  attachThread: (threadId: string) => void
  setRunId: (runId: string) => void
  appendToken: (text: string) => void
  resetAnswer: () => void
  setSaved: (citations: Citation[], extra: SqlResultExtra | null, tool: ToolResultExtra | null) => void
  fail: (error: ChatStreamError) => void
  finish: () => void
  stop: () => void
  clearDraft: () => void
  dismissError: () => void
  reset: () => void
}

const IDLE_STATE = {
  threadId: null,
  runId: null,
  pendingUserText: null,
  assistantText: '',
  citations: [] as Citation[],
  extra: null as SqlResultExtra | null,
  tool: null as ToolResultExtra | null,
  status: 'idle' as StreamStatus,
  error: null,
  failedQuestion: null,
  failedRunId: null,
  controller: null,
  finishedAt: 0,
}

export const useChatStreamStore = create<ChatStreamState>()((set, get) => ({
  ...IDLE_STATE,
  begin: (threadId, userText) => {
    get().controller?.abort()
    const controller = new AbortController()
    set({
      threadId,
      runId: null,
      pendingUserText: userText,
      assistantText: '',
      citations: [],
      extra: null,
      tool: null,
      status: 'streaming',
      error: null,
      failedQuestion: null,
      failedRunId: null,
      controller,
    })
    return controller
  },
  attachThread: (threadId) => set({ threadId }),
  setRunId: (runId) => set({ runId }),
  appendToken: (text) => set((state) => ({ assistantText: state.assistantText + text })),
  resetAnswer: () => set({ assistantText: '' }),
  setSaved: (citations, extra, tool) => set({ citations, extra, tool }),
  fail: (error) => set((state) => ({ error, failedQuestion: state.pendingUserText, failedRunId: state.runId })),
  finish: () => set({ status: 'finished', controller: null, finishedAt: Date.now() }),
  stop: () => get().controller?.abort(),
  clearDraft: () => set({ pendingUserText: null, runId: null, assistantText: '', citations: [], extra: null, tool: null }),
  dismissError: () => set({ error: null, failedQuestion: null, failedRunId: null }),
  reset: () => {
    get().controller?.abort()
    set(IDLE_STATE)
  },
}))
