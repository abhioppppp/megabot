import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect } from 'react'

import { fetchStoredTrace, traceKeys, type StoredTrace } from '@/features/trace/traceApi'
import type { RunTrace } from '@/features/trace/traceReducer'
import { stepsForRun, type TraceStep } from '@/features/trace/traceSteps'
import { DOCKED_TRACE_PANEL_QUERY } from '@/lib/breakpoints'
import { useLayoutStore } from '@/stores/layoutStore'
import { useTraceStore } from '@/stores/traceStore'

const NO_STEPS: TraceStep[] = []

export function useRun(runId: string | null): RunTrace | undefined {
  return useTraceStore((state) => (runId === null ? undefined : state.runs[runId]))
}

export function useRunSteps(runId: string | null): TraceStep[] {
  const run = useRun(runId)
  return run === undefined ? NO_STEPS : stepsForRun(run)
}

function rememberStoredTrace(trace: StoredTrace): void {
  const store = useTraceStore.getState()
  store.loadHistory(trace.runId, trace.records)
  store.linkMessage(trace.messageId, trace.runId)
}

export function useStoredTrace(threadId: string | undefined, messageId: string | null, enabled: boolean) {
  const query = useQuery({
    queryKey: traceKeys.stored(threadId ?? '', messageId ?? ''),
    queryFn: () => fetchStoredTrace(threadId ?? '', messageId ?? ''),
    enabled: enabled && threadId !== undefined && messageId !== null,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const data = query.data
  useEffect(() => {
    if (data !== undefined) {
      rememberStoredTrace(data)
    }
  }, [data])
  return query
}

function traceIsDocked(): boolean {
  return typeof window !== 'undefined' && window.matchMedia(DOCKED_TRACE_PANEL_QUERY).matches
}

export function revealDockedTracePanel(): void {
  if (traceIsDocked()) {
    useLayoutStore.getState().setTracePanelOpen(true)
  }
}

export function hideDockedTracePanel(): void {
  useLayoutStore.getState().setTracePanelOpen(false)
}

export function openTracePanel(): void {
  const layout = useLayoutStore.getState()
  if (traceIsDocked()) {
    layout.setTracePanelOpen(true)
  } else {
    layout.setTraceDrawerOpen(true)
  }
}

export function useViewTrace(threadId: string | undefined) {
  const queryClient = useQueryClient()
  return useCallback(
    async (messageId: string | null, knownRunId: string | null) => {
      const store = useTraceStore.getState()
      const liveRun = knownRunId === null ? undefined : store.runs[knownRunId]
      if (knownRunId !== null && (liveRun?.live === true || messageId === null)) {
        store.showRun(knownRunId)
        openTracePanel()
        return
      }
      if (threadId === undefined || messageId === null) {
        return
      }
      const trace = await queryClient.fetchQuery({
        queryKey: traceKeys.stored(threadId, messageId),
        queryFn: () => fetchStoredTrace(threadId, messageId),
        staleTime: Infinity,
      })
      rememberStoredTrace(trace)
      useTraceStore.getState().showRun(trace.runId)
      openTracePanel()
    },
    [threadId, queryClient],
  )
}
