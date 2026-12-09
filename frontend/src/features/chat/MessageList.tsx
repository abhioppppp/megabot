import { lazy, Suspense, type ReactNode, type RefObject } from 'react'

import type { Citation, MessageFeedback, SqlResultExtra, ToolResultExtra } from '@/features/chat/chatApi'
import { loadAnswerExtras } from '@/features/chat/answerChunks'
import { CitationProvider, type OpenSource } from '@/features/chat/Citations'
import { MarkdownMessage } from '@/features/chat/MarkdownMessage'
import { MessageActions } from '@/features/chat/MessageActions'
import { PlanCard } from '@/features/chat/PlanCard'
import { readPlan } from '@/features/trace/planView'
import { useRun, useRunSteps, useStoredTrace } from '@/features/trace/useRunTrace'
import { useSmoothText } from '@/hooks/useSmoothText'
import { shouldVirtualize } from '@/lib/virtualization'
import { useTraceStore } from '@/stores/traceStore'

export interface DisplayMessage {
  key: string
  messageId: string | null
  runId: string | null
  streaming: boolean
  role: 'user' | 'assistant' | 'system'
  content: string
  citations: Citation[]
  extra: SqlResultExtra | null
  tool: ToolResultExtra | null
  feedback: MessageFeedback | null
}

const AnswerExtras = lazy(loadAnswerExtras)
const VirtualMessages = lazy(() => import('@/features/chat/VirtualMessages'))

const ANSWER_DELAY_MS = 150

function UserBubble({ content }: { content: string }) {
  return (
    <div className="rise-in flex justify-end">
      <div className="aurora-gradient max-w-[85%] rounded-2xl rounded-br-md px-4 py-2.5 text-sm whitespace-pre-wrap text-white shadow-glow">
        {content}
      </div>
    </div>
  )
}

function TypingIndicator() {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-1 py-1.5">
      <span className="sr-only">GenWorxBot is writing a reply</span>
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          aria-hidden="true"
          className="typing-dot size-1.5 rounded-full bg-violet-soft"
          style={{ animationDelay: `${delay}ms` }}
        />
      ))}
    </div>
  )
}

function useTurnRunId(message: DisplayMessage, threadId: string | undefined): string | null {
  const linked = useTraceStore((state) => (message.messageId === null ? undefined : state.messageRuns[message.messageId]))
  const query = useStoredTrace(threadId, message.messageId, message.runId === null && linked === undefined)
  return message.runId ?? linked ?? query.data?.runId ?? null
}

interface AssistantTurnProps {
  message: DisplayMessage
  threadId: string | undefined
  openSource: OpenSource
  canRegenerate: boolean
  onRegenerate: () => void
}

function AssistantTurn({ message, threadId, openSource, canRegenerate, onRegenerate }: AssistantTurnProps) {
  const runId = useTurnRunId(message, threadId)
  const run = useRun(runId)
  const steps = useRunSteps(runId)
  const plan = readPlan(steps)
  const shownText = useSmoothText(message.content, message.streaming)
  const running = message.streaming && (run?.live ?? true)
  const waiting = message.streaming && shownText === ''
  const hasAnswer = message.content !== '' || message.streaming

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
      <div className="rise-in">
        <PlanCard plan={plan} running={running} />
      </div>
      {hasAnswer && (
        <div
          className="rise-in glass rounded-2xl rounded-tl-md px-4 py-3"
          style={{ animationDelay: `${ANSWER_DELAY_MS}ms` }}
          aria-busy={message.streaming || undefined}
        >
          <CitationProvider citations={message.citations} openSource={openSource}>
            {waiting ? <TypingIndicator /> : <MarkdownMessage content={shownText} streaming={message.streaming} />}
            {!message.streaming && (
              <Suspense fallback={null}>
                <AnswerExtras message={message} steps={steps} openSource={openSource} />
              </Suspense>
            )}
          </CitationProvider>
        </div>
      )}
      {!message.streaming && (
        <MessageActions
          threadId={threadId}
          messageId={message.messageId}
          runId={runId}
          content={message.content}
          feedback={message.feedback}
          canRegenerate={canRegenerate}
          onRegenerate={onRegenerate}
        />
      )}
    </div>
  )
}

interface MessageListProps {
  messages: DisplayMessage[]
  threadId: string | undefined
  openSource: OpenSource
  canRegenerate: boolean
  onRegenerate: () => void
  scrollRef?: RefObject<HTMLElement | null>
}

export type RenderMessage = (message: DisplayMessage, index: number) => ReactNode

function lastAssistantIndex(messages: readonly DisplayMessage[]): number {
  const last = messages.at(-1)
  return last?.role === 'assistant' ? messages.length - 1 : -1
}

export function MessageList({ messages, threadId, openSource, canRegenerate, onRegenerate, scrollRef }: MessageListProps) {
  const regenerableIndex = canRegenerate ? lastAssistantIndex(messages) : -1
  const renderMessage: RenderMessage = (message, index) =>
    message.role === 'user' ? (
      <UserBubble key={message.key} content={message.content} />
    ) : (
      <AssistantTurn
        key={message.key}
        message={message}
        threadId={threadId}
        openSource={openSource}
        canRegenerate={index === regenerableIndex}
        onRegenerate={onRegenerate}
      />
    )
  if (scrollRef !== undefined && shouldVirtualize(messages.length)) {
    return (
      <Suspense fallback={null}>
        <VirtualMessages messages={messages} scrollRef={scrollRef} renderMessage={renderMessage} />
      </Suspense>
    )
  }
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-6">
      {messages.map(renderMessage)}
    </div>
  )
}
