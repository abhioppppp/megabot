import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { deleteThread, listMessages, listThreads } from '@/features/chat/chatApi'

export const threadKeys = {
  all: ['threads'] as const,
  messages: (threadId: string) => ['threads', threadId, 'messages'] as const,
}

export function useThreads() {
  return useQuery({ queryKey: threadKeys.all, queryFn: listThreads })
}

export function useMessages(threadId: string | undefined) {
  return useQuery({
    queryKey: threadKeys.messages(threadId ?? ''),
    queryFn: () => listMessages(threadId ?? ''),
    enabled: threadId !== undefined,
    retry: false,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  })
}

export function useDeleteThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: deleteThread,
    onSuccess: (_result, threadId) => {
      queryClient.removeQueries({ queryKey: threadKeys.messages(threadId) })
      return queryClient.invalidateQueries({ queryKey: threadKeys.all, exact: true })
    },
  })
}
