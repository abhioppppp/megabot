import { ArrowDown } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { useShallow } from 'zustand/react/shallow'

import { Button } from '@/components/kit/Button'
import { preloadAnswerChunks } from '@/features/chat/answerChunks'
import type { Citation, ChatMessage, RetrievalOptions, SqlResultExtra, ToolResultExtra } from '@/features/chat/chatApi'
import { ChatNotice } from '@/features/chat/ChatNotice'
import { Composer } from '@/features/chat/Composer'
import { MessageList, type DisplayMessage } from '@/features/chat/MessageList'
import { streamAnnouncement } from '@/features/chat/streamAnnouncement'
import { useMessages } from '@/features/chat/queries'
import { useRetrievalOptions } from '@/features/chat/retrievalOptions'
import { SourceDrawer } from '@/features/chat/SourceDrawer'
import { findLastQuestion, useRegenerate, useSendMessage } from '@/features/chat/useSendMessage'
import { WelcomeScreen } from '@/features/chat/WelcomeScreen'
import { readPlan, type PlanRoute } from '@/features/trace/planView'
import { hideDockedTracePanel, useRunSteps } from '@/features/trace/useRunTrace'
import { useStickToBottom } from '@/hooks/useStickToBottom'
import { focusComposerSoon } from '@/lib/domIds'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'
import { useChatStreamStore } from '@/stores/chatStreamStore'
import { composerDraftKey, useComposerStore } from '@/stores/composerStore'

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
      runId: state.runId,
      pendingUserText: state.pendingUserText,
      assistantText: state.assistantText,
      citations: state.citations,
      extra: state.extra,
      tool: state.tool,
      status: state.status,
      error: state.error,
      failedQuestion: state.failedQuestion,
      failedRunId: state.failedRunId,
      finishedAt: state.finishedAt,
      stop: state.stop,
      clearDraft: state.clearDraft,
      dismissError: state.dismissError,
    })),
  )
  return { ...stream, isCurrent: stream.threadId === (threadId ?? null) }
}

function messageKey(role: DisplayMessage['role'], index: number): string {
  return `${role}-${index}`
}

function toDisplayMessages(saved: ChatMessage[]): DisplayMessage[] {
  return saved.map((message, index) => ({
    key: messageKey(message.role, index),
    messageId: message.role === 'assistant' ? message.id : null,
    runId: null,
    streaming: false,
    role: message.role,
    content: message.content,
    citations: message.citations,
    extra: message.extra,
    tool: message.tool ?? null,
    feedback: message.feedback ?? null,
  }))
}

interface DraftInput {
  firstIndex: number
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
    key: messageKey('user', draft.firstIndex),
    messageId: null,
    runId: null,
    streaming: false,
    role: 'user',
    content: draft.pendingUserText,
    citations: [],
    extra: null,
    tool: null,
    feedback: null,
  }
  if (draft.assistantText === '' && !draft.streaming && draft.runId === null) {
    return [user]
  }
  const assistant: DisplayMessage = {
    key: messageKey('assistant', draft.firstIndex + 1),
    messageId: null,
    runId: draft.runId,
    streaming: draft.streaming,
    role: 'assistant',
    content: draft.assistantText,
    citations: draft.citations,
    extra: draft.extra,
    tool: draft.tool,
    feedback: null,
  }
  return [user, assistant]
}

function useFailedRoute(failedRunId: string | null): PlanRoute | null {
  const steps = useRunSteps(failedRunId)
  return readPlan(steps)?.route ?? null
}

function ScrollToBottomButton({ onClick }: { onClick: () => void }) {
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-3 flex justify-center">
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="rise-in glass-strong pointer-events-auto rounded-full shadow-float"
        onClick={onClick}
      >
        <ArrowDown aria-hidden="true" />
        Jump to latest
      </Button>
    </div>
  )
}

export function ChatView({ threadId }: { threadId: string | undefined }) {
  const messagesQuery = useMessages(threadId)
  const stream = useThreadStream(threadId)
  const sendMessage = useSendMessage(threadId)
  const regenerate = useRegenerate(threadId)
  const readRetrievalOptions = useRetrievalOptions()
  const mode = useChatOptionsStore((state) => state.mode)
  const setMode = useChatOptionsStore((state) => state.setMode)
  const setComposerDraft = useComposerStore((state) => state.setDraft)
  const { clearDraft, isCurrent, status, finishedAt, pendingUserText } = stream
  const [openCitation, setOpenCitation] = useState<Citation | null>(null)
  const { containerRef, contentRef, handleScroll, stickToBottom, atBottom } = useStickToBottom()
  const failedRoute = useFailedRoute(isCurrent ? stream.failedRunId : null)

  useEffect(preloadAnswerChunks, [])

  const refreshedAfterFinish = messagesQuery.dataUpdatedAt >= finishedAt
  const draftSettled = status === 'finished' && refreshedAfterFinish

  useEffect(() => {
    if (isCurrent && draftSettled && pendingUserText !== null) {
      clearDraft()
    }
  }, [isCurrent, draftSettled, pendingUserText, clearDraft])

  const isStreaming = status === 'streaming'
  const messages = useMemo(() => {
    const saved = toDisplayMessages(messagesQuery.data ?? [])
    if (!isCurrent || draftSettled) {
      return saved
    }
    const drafts = draftMessages({
      firstIndex: saved.length,
      pendingUserText: stream.pendingUserText,
      assistantText: stream.assistantText,
      citations: stream.citations,
      extra: stream.extra,
      tool: stream.tool,
      runId: stream.runId,
      streaming: isStreaming,
    })
    return [...saved, ...drafts]
  }, [
    messagesQuery.data,
    isCurrent,
    draftSettled,
    isStreaming,
    stream.pendingUserText,
    stream.assistantText,
    stream.citations,
    stream.extra,
    stream.tool,
    stream.runId,
  ])

  const visibleError = isCurrent ? stream.error : null
  const announcement = isCurrent ? streamAnnouncement(status, stream.assistantText, visibleError !== null) : ''

  function handleSend(content: string, options: RetrievalOptions = readRetrievalOptions()) {
    stickToBottom()
    void sendMessage(content, options)
  }

  function handleRegenerate() {
    stickToBottom()
    void regenerate(readRetrievalOptions())
  }

  function handleRetry() {
    const saved = messagesQuery.data ?? []
    const lastQuestion = saved[findLastQuestion(saved)]
    const question = stream.failedQuestion
    if (question === null || lastQuestion?.content === question) {
      handleRegenerate()
      return
    }
    handleSend(question)
  }

  function handlePickSuggestion(prompt: string) {
    setComposerDraft(composerDraftKey(threadId), prompt)
    focusComposerSoon()
  }

  const showWelcome = messages.length === 0 && !messagesQuery.isLoading && !messagesQuery.isError

  useEffect(() => {
    if (showWelcome) {
      hideDockedTracePanel()
    }
  }, [showWelcome])

  return (
    <div className="flex h-full flex-col">
      <div className="relative min-h-0 flex-1">
        <div ref={containerRef} onScroll={handleScroll} className="h-full overflow-y-auto">
          <div
            ref={contentRef}
            className="mx-auto flex min-h-full w-full max-w-3xl min-w-0 flex-col gap-6 px-6 py-8"
          >
            {messagesQuery.isError ? (
              <MissingThread />
            ) : showWelcome ? (
              <WelcomeScreen onPick={handlePickSuggestion} />
            ) : (
              <MessageList
                messages={messages}
                threadId={threadId}
                openSource={setOpenCitation}
                canRegenerate={!isStreaming && threadId !== undefined}
                onRegenerate={handleRegenerate}
                scrollRef={containerRef}
              />
            )}
            {visibleError !== null && (
              <ChatNotice
                error={visibleError}
                mode={mode}
                failedRoute={failedRoute}
                onRetry={handleRetry}
                onDismiss={stream.dismissError}
                onSwitchMode={setMode}
              />
            )}
          </div>
        </div>
        {!atBottom && <ScrollToBottomButton onClick={() => stickToBottom(true)} />}
        <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
          {announcement}
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl px-6 pt-2 pb-5">
        <Composer threadId={threadId} isStreaming={isStreaming} onSend={handleSend} onStop={stream.stop} />
      </div>
      <SourceDrawer citation={openCitation} onClose={() => setOpenCitation(null)} />
    </div>
  )
}
