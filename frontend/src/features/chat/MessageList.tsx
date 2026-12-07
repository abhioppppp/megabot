import { Activity } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import type { Citation, SqlResultExtra, ToolResultExtra } from '@/features/chat/chatApi'
import { CitationProvider, type OpenSource } from '@/features/chat/Citations'
import { MarkdownMessage } from '@/features/chat/MarkdownMessage'
import { PlanCard } from '@/features/chat/PlanCard'
import { SourceChips, type ToolCallChip } from '@/features/chat/SourceChips'
import { SqlResult } from '@/features/chat/SqlResult'
import { ToolChart } from '@/features/chat/ToolChart'
import { readPlan } from '@/features/trace/planView'
import type { TraceStep } from '@/features/trace/traceSteps'
import { useRun, useRunSteps, useStoredTrace, useViewTrace } from '@/features/trace/useRunTrace'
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
}

const ANSWER_DELAY_MS = 150

function UserBubble({ content }: { content: string }) {
  return (
    <div className="rise-in flex justify-end">
      <div className="aurora-gradient max-w-[85%] rounded-2xl rounded-br-md px-4 py-2.5 text-sm whitespace-pre-wrap text-white shadow-[0_10px_30px_-12px_rgba(124,92,255,0.8)]">
        {content}
      </div>
    </div>
  )
}

export function TypingIndicator() {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-1 py-1.5">
      <span className="sr-only">GenWorksBot is writing a reply</span>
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

function toolChips(steps: TraceStep[]): ToolCallChip[] {
  return steps.flatMap((step) => {
    if (step.node !== 'tool_node' || typeof step.output.tool !== 'string' || 'error' in step.output) {
      return []
    }
    const args = step.output.args
    const record = args !== null && typeof args === 'object' && !Array.isArray(args) ? (args as Record<string, unknown>) : {}
    return [{ tool: step.output.tool, args: record }]
  })
}

interface ViewTraceButtonProps {
  threadId: string | undefined
  messageId: string | null
  runId: string | null
}

export function ViewTraceButton({ threadId, messageId, runId }: ViewTraceButtonProps) {
  const viewTrace = useViewTrace(threadId)
  const [failed, setFailed] = useState(false)
  if (messageId === null && runId === null) {
    return null
  }
  async function handleClick() {
    setFailed(false)
    try {
      await viewTrace(messageId, runId)
    } catch {
      setFailed(true)
    }
  }
  return (
    <div className="flex items-center gap-2">
      <Button type="button" variant="ghost" size="xs" onClick={handleClick} className="text-muted-foreground">
        <Activity aria-hidden="true" />
        View trace
      </Button>
      {failed && <span className="text-xs text-destructive">Trace not available</span>}
    </div>
  )
}

interface AssistantTurnProps {
  message: DisplayMessage
  threadId: string | undefined
  openSource: OpenSource
}

function useTurnRunId(message: DisplayMessage, threadId: string | undefined): string | null {
  const linked = useTraceStore((state) => (message.messageId === null ? undefined : state.messageRuns[message.messageId]))
  const query = useStoredTrace(threadId, message.messageId, message.runId === null && linked === undefined)
  return message.runId ?? linked ?? query.data?.runId ?? null
}

function AssistantTurn({ message, threadId, openSource }: AssistantTurnProps) {
  const runId = useTurnRunId(message, threadId)
  const run = useRun(runId)
  const steps = useRunSteps(runId)
  const plan = readPlan(steps)
  const running = message.streaming && (run?.live ?? true)
  const waiting = message.streaming && message.content === ''
  const hasAnswer = message.content !== '' || waiting

  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
      <div className="rise-in">
        <PlanCard plan={plan} running={running} />
      </div>
      {hasAnswer && (
        <div className="rise-in glass rounded-2xl rounded-tl-md px-4 py-3" style={{ animationDelay: `${ANSWER_DELAY_MS}ms` }}>
          <CitationProvider citations={message.citations} openSource={openSource}>
            {waiting ? <TypingIndicator /> : <MarkdownMessage content={message.content} />}
            {!message.streaming && (
              <div className="mt-3 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
                <SourceChips
                  citations={message.citations}
                  extra={message.extra}
                  tools={toolChips(steps)}
                  links={message.tool?.links ?? []}
                  openSource={openSource}
                />
                {message.tool?.chart != null && <ToolChart chart={message.tool.chart} />}
                {message.extra !== null && <SqlResult result={message.extra} />}
              </div>
            )}
          </CitationProvider>
        </div>
      )}
      {!message.streaming && <ViewTraceButton threadId={threadId} messageId={message.messageId} runId={runId} />}
    </div>
  )
}

interface MessageListProps {
  messages: DisplayMessage[]
  threadId: string | undefined
  openSource: OpenSource
}

export function MessageList({ messages, threadId, openSource }: MessageListProps) {
  return (
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-6">
      {messages.map((message) =>
        message.role === 'user' ? (
          <UserBubble key={message.key} content={message.content} />
        ) : (
          <AssistantTurn key={message.key} message={message} threadId={threadId} openSource={openSource} />
        ),
      )}
    </div>
  )
}
