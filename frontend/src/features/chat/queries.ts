import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  deleteThread,
  listMessages,
  listThreads,
  setMessageFeedback,
  updateThread,
  type ChatMessage,
  type MessageFeedback,
  type Thread,
  type ThreadUpdate,
} from '@/features/chat/chatApi'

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

export interface ThreadUpdateVariables {
  threadId: string
  update: ThreadUpdate
}

export function applyThreadUpdate(thread: Thread, update: ThreadUpdate, now: Date = new Date()): Thread {
  const title = update.title ?? thread.title
  if (update.pinned === undefined) {
    return { ...thread, title }
  }
  const pinnedAt = update.pinned ? (thread.pinned_at ?? now.toISOString()) : null
  return { ...thread, title, pinned_at: pinnedAt }
}

export function useUpdateThread() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ threadId, update }: ThreadUpdateVariables) => updateThread(threadId, update),
    onMutate: async ({ threadId, update }) => {
      await queryClient.cancelQueries({ queryKey: threadKeys.all, exact: true })
      const previous = queryClient.getQueryData<Thread[]>(threadKeys.all)
      queryClient.setQueryData<Thread[]>(threadKeys.all, (threads) =>
        threads?.map((thread) => (thread.id === threadId ? applyThreadUpdate(thread, update) : thread)),
      )
      return { previous }
    },
    onError: (_error, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(threadKeys.all, context.previous)
      }
    },
    onSuccess: (updated) => {
      queryClient.setQueryData<Thread[]>(threadKeys.all, (threads) =>
        threads?.map((thread) => (thread.id === updated.id ? updated : thread)),
      )
    },
  })
}

export interface FeedbackVariables {
  messageId: string
  value: MessageFeedback | null
}

function withFeedback(messages: ChatMessage[] | undefined, messageId: string, value: MessageFeedback | null) {
  return messages?.map((message) => (message.id === messageId ? { ...message, feedback: value } : message))
}

export function useMessageFeedback(threadId: string) {
  const queryClient = useQueryClient()
  const key = threadKeys.messages(threadId)
  return useMutation({
    mutationFn: ({ messageId, value }: FeedbackVariables) => setMessageFeedback(threadId, messageId, value),
    onMutate: async ({ messageId, value }) => {
      await queryClient.cancelQueries({ queryKey: key })
      const previous = queryClient.getQueryData<ChatMessage[]>(key)
      queryClient.setQueryData<ChatMessage[]>(key, (messages) => withFeedback(messages, messageId, value))
      return { previous }
    },
    onError: (_error, _variables, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(key, context.previous)
      }
    },
  })
}
