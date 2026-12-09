import { useQueryClient } from '@tanstack/react-query'

import { useAuthStore } from '@/stores/authStore'
import { useChatStreamStore } from '@/stores/chatStreamStore'
import { useTraceStore } from '@/stores/traceStore'

export function useSignOut(): () => void {
  const logout = useAuthStore((state) => state.logout)
  const resetStream = useChatStreamStore((state) => state.reset)
  const resetTraces = useTraceStore((state) => state.reset)
  const queryClient = useQueryClient()

  return () => {
    resetStream()
    resetTraces()
    logout()
    queryClient.clear()
  }
}
