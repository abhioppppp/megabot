import { create } from 'zustand'

import type { Citation } from '@/features/chat/chatApi'
import { EMPTY_TRACE_STATE, traceReducer, type TraceAction, type TraceState } from '@/features/trace/traceReducer'
import type { TraceRecord } from '@/features/trace/traceTypes'

interface TraceStoreState extends TraceState {
  activeRunId: string | null
  liveRunId: string | null
  citations: Record<string, Citation[]>
  messageRuns: Record<string, string>
  dispatch: (action: TraceAction) => void
  startLiveRun: (runId: string) => void
  receive: (runId: string, records: TraceRecord[]) => void
  finishLiveRun: () => void
  loadHistory: (runId: string, records: TraceRecord[]) => void
  showRun: (runId: string) => void
  setCitations: (runId: string, citations: Citation[]) => void
  linkMessage: (messageId: string, runId: string) => void
  forgetRun: (runId: string) => void
  reset: () => void
}

const INITIAL = {
  ...EMPTY_TRACE_STATE,
  activeRunId: null,
  liveRunId: null,
  citations: {},
  messageRuns: {},
}

export const useTraceStore = create<TraceStoreState>()((set, get) => ({
  ...INITIAL,
  dispatch: (action) => set((state) => traceReducer(state, action)),
  startLiveRun: (runId) => {
    get().dispatch({ type: 'run_started', runId })
    set({ activeRunId: runId, liveRunId: runId })
  },
  receive: (runId, records) => get().dispatch({ type: 'events_received', runId, records }),
  finishLiveRun: () => {
    const runId = get().liveRunId
    if (runId !== null) {
      get().dispatch({ type: 'run_finished', runId })
    }
    set({ liveRunId: null })
  },
  loadHistory: (runId, records) => get().dispatch({ type: 'history_loaded', runId, records }),
  showRun: (runId) => set({ activeRunId: runId }),
  setCitations: (runId, citations) => set((state) => ({ citations: { ...state.citations, [runId]: citations } })),
  linkMessage: (messageId, runId) => set((state) => ({ messageRuns: { ...state.messageRuns, [messageId]: runId } })),
  forgetRun: (runId) =>
    set((state) => ({
      runs: Object.fromEntries(Object.entries(state.runs).filter(([id]) => id !== runId)),
      messageRuns: Object.fromEntries(Object.entries(state.messageRuns).filter(([, linked]) => linked !== runId)),
      activeRunId: state.activeRunId === runId ? null : state.activeRunId,
    })),
  reset: () => set(INITIAL),
}))
