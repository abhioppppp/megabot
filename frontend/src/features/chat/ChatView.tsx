import { Sparkles } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useShallow } from 'zustand/react/shallow'

import type { Citation, ChatMessage, RetrievalOptions, SqlResultExtra, ToolResultExtra } from '@/features/chat/chatApi'
import { ChatNotice } from '@/features/chat/ChatNotice'
import { Composer } from '@/features/chat/Composer'
import { MessageList, type DisplayMessage } from '@/features/chat/MessageList'
import { useMessages } from '@/features/chat/queries'
import { SourceDrawer } from '@/features/chat/SourceDrawer'
import { useSendMessage } from '@/features/chat/useSendMessage'
import { useStickToBottom } from '@/hooks/useStickToBottom'
import { useChatStreamStore } from '@/stores/chatStreamStore'

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-center text-muted-foreground">
      <div className="aurora-gradient flex size-12 items-center justify-center rounded-2xl text-white shadow-[0_0_40px_rgba(124,92,255,0.45)]">
        <Sparkles className="size-6" aria-hidden="true" />
      </div>
      <h1 className="font-heading text-2xl font-semibold text-foreground">
        Ask <span className="aurora-text-gradient">anything</span>
      </h1>
      <p className="max-w-md text-sm">
        GenWorksBot plans each answer: it reads your documents, queries your tables or calls a tool, and shows every step in the trace panel.
      </p>
    </div>
  )
}

function MissingThread() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
      <p>This chat could not be loaded. It may have been deleted.</p>
      <Link to="/" className="text-violet-soft underline underline-offset-2">
        Start a new chat
      </Link>
    </div>
  )
}

function useThreadStream(threadId: string | undefined) {
  const stream = useChatStreamStore(
    useShallow((state) => ({
      threadId: state.threadId,
      runId: state.runId,
      pendingUserText: state.pendingUserText,
      assistantText: state.assistantText,
      citations: state.citations,
      extra: state.extra,
      tool: state.tool,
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
  return saved.map((message) => ({
    key: message.id,
    messageId: message.role === 'assistant' ? message.id : null,
    runId: null,
    streaming: false,
    role: message.role,
    content: message.content,
    citations: message.citations,
    extra: message.extra,
    tool: message.tool ?? null,
  }))
}

interface DraftInput {
  pendingUserText: string | null
  assistantText: string
  citations: Citation[]
  extra: SqlResultExtra | null
  tool: ToolResultExtra | null
  runId: string | null
  streaming: boolean
}

function draftMessages(draft: DraftInput): DisplayMessage[] {
  if (draft.pendingUserText === null) {
    return []
  }
  const user: DisplayMessage = {
    key: 'draft-user',
    messageId: null,
    runId: null,
    streaming: false,
    role: 'user',
    content: draft.pendingUserText,
    citations: [],
    extra: null,
    tool: null,
  }
  if (draft.assistantText === '' && !draft.streaming && draft.runId === null) {
    return [user]
  }
  const assistant: DisplayMessage = {
    key: 'draft-assistant',
    messageId: null,
    runId: draft.runId,
    streaming: draft.streaming,
    role: 'assistant',
    content: draft.assistantText,
    citations: draft.citations,
    extra: draft.extra,
    tool: draft.tool,
  }
  return [user, assistant]
}

export function ChatView({ threadId }: { threadId: string | undefined }) {
  const messagesQuery = useMessages(threadId)
  const stream = useThreadStream(threadId)
  const sendMessage = useSendMessage(threadId)
  const { clearDraft, isCurrent, status, finishedAt, pendingUserText } = stream
  const [openCitation, setOpenCitation] = useState<Citation | null>(null)

  useEffect(() => {
    const refreshedAfterFinish = messagesQuery.dataUpdatedAt >= finishedAt
    if (isCurrent && status === 'finished' && pendingUserText !== null && refreshedAfterFinish) {
      clearDraft()
    }
  }, [isCurrent, status, finishedAt, pendingUserText, messagesQuery.dataUpdatedAt, clearDraft])

  const isStreaming = status === 'streaming'
  const messages = useMemo(() => {
    const saved = toDisplayMessages(messagesQuery.data ?? [])
    const drafts = draftMessages({
      pendingUserText: stream.pendingUserText,
      assistantText: stream.assistantText,
      citations: stream.citations,
      extra: stream.extra,
      tool: stream.tool,
      runId: stream.runId,
      streaming: isStreaming,
    })
    return isCurrent ? [...saved, ...drafts] : saved
  }, [
    messagesQuery.data,
    isCurrent,
    isStreaming,
    stream.pendingUserText,
    stream.assistantText,
    stream.citations,
    stream.extra,
    stream.tool,
    stream.runId,
  ])

  const visibleError = isCurrent ? stream.error : null
  const { containerRef, handleScroll, stickToBottom } = useStickToBottom(
    `${messages.length}:${stream.assistantText.length}:${visibleError?.code ?? ''}`,
  )

  function handleSend(content: string, options: RetrievalOptions) {
    stickToBottom()
    void sendMessage(content, options)
  }

  if (messagesQuery.isError) {
    return <MissingThread />
  }

  return (
    <div className="flex h-full flex-col">
      <div ref={containerRef} onScroll={handleScroll} className="flex-1 overflow-y-auto">
        <div className="mx-auto flex min-h-full w-full max-w-3xl min-w-0 flex-col gap-6 px-6 py-8">
          {messages.length === 0 && !messagesQuery.isLoading ? (
            <EmptyState />
          ) : (
            <MessageList messages={messages} threadId={threadId} openSource={setOpenCitation} />
          )}
          {visibleError !== null && <ChatNotice error={visibleError} />}
        </div>
      </div>
      <div className="px-6 pt-2 pb-5">
        <Composer isStreaming={isStreaming} onSend={handleSend} onStop={stream.stop} />
      </div>
      <SourceDrawer citation={openCitation} onClose={() => setOpenCitation(null)} />
    </div>
  )
}
