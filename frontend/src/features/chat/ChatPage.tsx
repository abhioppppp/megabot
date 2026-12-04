import { MessageSquare } from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { Link, useParams } from 'react-router'
import { useShallow } from 'zustand/react/shallow'

import type { ChatMessage } from '@/features/chat/chatApi'
import { ChatNotice } from '@/features/chat/ChatNotice'
import { Composer } from '@/features/chat/Composer'
import { MessageList, type DisplayMessage } from '@/features/chat/MessageList'
import { useMessages } from '@/features/chat/queries'
import { useSendMessage } from '@/features/chat/useSendMessage'
import { useStickToBottom } from '@/hooks/useStickToBottom'
import { useChatStreamStore } from '@/stores/chatStreamStore'

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-center text-muted-foreground">
      <MessageSquare className="size-8" />
      <p className="text-base font-medium text-foreground">Start a conversation</p>
      <p className="max-w-sm text-sm">
        Ask a question below. Press Enter to send and Shift+Enter for a new line.
      </p>
    </div>
  )
}

function MissingThread() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
      <p>This chat could not be loaded. It may have been deleted.</p>
      <Link to="/" className="text-primary underline underline-offset-2">
        Start a new chat
      </Link>
    </div>
  )
}

function useThreadStream(threadId: string | undefined) {
  const stream = useChatStreamStore(
    useShallow((state) => ({
      threadId: state.threadId,
      pendingUserText: state.pendingUserText,
      assistantText: state.assistantText,
      status: state.status,
      error: state.error,
      finishedAt: state.finishedAt,
      stop: state.stop,
      clearDraft: state.clearDraft,
    })),
  )
  return { ...stream, isCurrent: stream.threadId === (threadId ?? null) }
}

function toDisplayMessages(saved: ChatMessage[]): DisplayMessage[] {
  return saved.map((message) => ({ key: message.id, role: message.role, content: message.content }))
}

function draftMessages(pendingUserText: string | null, assistantText: string): DisplayMessage[] {
  if (pendingUserText === null) {
    return []
  }
  const drafts: DisplayMessage[] = [{ key: 'draft-user', role: 'user', content: pendingUserText }]
  if (assistantText !== '') {
    drafts.push({ key: 'draft-assistant', role: 'assistant', content: assistantText })
  }
  return drafts
}

function ChatView({ threadId }: { threadId: string | undefined }) {
  const messagesQuery = useMessages(threadId)
  const stream = useThreadStream(threadId)
  const sendMessage = useSendMessage(threadId)
  const { clearDraft, isCurrent, status, finishedAt, pendingUserText } = stream

  useEffect(() => {
    const refreshedAfterFinish = messagesQuery.dataUpdatedAt >= finishedAt
    if (isCurrent && status === 'finished' && pendingUserText !== null && refreshedAfterFinish) {
      clearDraft()
    }
  }, [isCurrent, status, finishedAt, pendingUserText, messagesQuery.dataUpdatedAt, clearDraft])

  const messages = useMemo(() => {
    const saved = toDisplayMessages(messagesQuery.data ?? [])
    return isCurrent ? [...saved, ...draftMessages(stream.pendingUserText, stream.assistantText)] : saved
  }, [messagesQuery.data, isCurrent, stream.pendingUserText, stream.assistantText])

  const isStreaming = status === 'streaming'
  const visibleError = isCurrent ? stream.error : null
  const { containerRef, handleScroll, stickToBottom } = useStickToBottom(
    `${messages.length}:${stream.assistantText.length}:${visibleError?.code ?? ''}`,
  )

  function handleSend(content: string) {
    stickToBottom()
    void sendMessage(content)
  }

  if (messagesQuery.isError) {
    return <MissingThread />
  }

  return (
    <div className="flex h-full flex-col">
      <div ref={containerRef} onScroll={handleScroll} className="flex-1 overflow-y-auto">
        <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col gap-6 px-6 py-8">
          {messages.length === 0 && !messagesQuery.isLoading ? (
            <EmptyState />
          ) : (
            <MessageList
              messages={messages}
              isWaitingForFirstToken={isCurrent && isStreaming && stream.assistantText === ''}
            />
          )}
          {visibleError !== null && <ChatNotice error={visibleError} />}
        </div>
      </div>
      <div className="border-t border-border bg-background px-6 py-4">
        <Composer isStreaming={isStreaming} onSend={handleSend} onStop={stream.stop} />
      </div>
    </div>
  )
}

export function ChatPage() {
  const { threadId } = useParams()
  return <ChatView key={threadId ?? 'new'} threadId={threadId} />
}
