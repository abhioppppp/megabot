import { create } from 'zustand'

import type { Citation } from '@/features/chat/chatApi'

export interface ChatStreamError {
  code: string
  message: string
  resetAt: string | null
}

export type StreamStatus = 'idle' | 'streaming' | 'finished'

interface ChatStreamState {
  threadId: string | null
  pendingUserText: string | null
  assistantText: string
  citations: Citation[]
  status: StreamStatus
  error: ChatStreamError | null
  controller: AbortController | null
  finishedAt: number
  begin: (threadId: string | null, userText: string) => AbortController
  attachThread: (threadId: string) => void
  appendToken: (text: string) => void
  setCitations: (citations: Citation[]) => void
  fail: (error: ChatStreamError) => void
  finish: () => void
  stop: () => void
  clearDraft: () => void
  reset: () => void
}

const IDLE_STATE = {
  threadId: null,
  pendingUserText: null,
  assistantText: '',
  citations: [] as Citation[],
  status: 'idle' as StreamStatus,
  error: null,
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
      pendingUserText: userText,
      assistantText: '',
      citations: [],
      status: 'streaming',
      error: null,
      controller,
    })
    return controller
  },
  attachThread: (threadId) => set({ threadId }),
  appendToken: (text) => set((state) => ({ assistantText: state.assistantText + text })),
  setCitations: (citations) => set({ citations }),
  fail: (error) => set({ error }),
  finish: () => set({ status: 'finished', controller: null, finishedAt: Date.now() }),
  stop: () => get().controller?.abort(),
  clearDraft: () => set({ pendingUserText: null, assistantText: '', citations: [] }),
  reset: () => {
    get().controller?.abort()
    set(IDLE_STATE)
  },
}))
