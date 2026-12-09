import { lazy, Suspense } from 'react'

import type { DisplayMessage } from '@/features/chat/MessageList'
import type { OpenSource } from '@/features/chat/Citations'
import { SourceChips, type ToolCallChip } from '@/features/chat/SourceChips'
import { ToolChart } from '@/features/chat/ToolChart'
import type { TraceStep } from '@/features/trace/traceSteps'

const SqlResult = lazy(() => import('@/features/chat/SqlResult').then((module) => ({ default: module.SqlResult })))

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

interface AnswerExtrasProps {
  message: DisplayMessage
  steps: TraceStep[]
  openSource: OpenSource
}

export default function AnswerExtras({ message, steps, openSource }: AnswerExtrasProps) {
  return (
    <div className="mt-3 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2">
      <SourceChips
        citations={message.citations}
        extra={message.extra}
        tools={toolChips(steps)}
        links={message.tool?.links ?? []}
        openSource={openSource}
      />
      {message.tool?.chart != null && <ToolChart chart={message.tool.chart} />}
      {message.extra !== null && (
        <Suspense fallback={<div className="mt-3 h-24 animate-pulse rounded-md bg-white/5" />}>
          <SqlResult result={message.extra} />
        </Suspense>
      )}
    </div>
  )
}
