import type { Citation } from '@/features/chat/chatApi'
import { SkippedCard, StepCard, SummaryCard } from '@/features/trace/cards/GenericStepCards'
import { LlmCallCard } from '@/features/trace/cards/LlmCallCard'
import { PlanStepCard } from '@/features/trace/cards/PlanStepCard'
import { RetrievalCard } from '@/features/trace/cards/RetrievalCard'
import { RetrievalDecisionCard } from '@/features/trace/cards/RetrievalDecisionCard'
import { CacheCard, CriticRetryCard, CriticVerdictCard, GuardCard, MemoryCard } from '@/features/trace/cards/SafeguardCards'
import { SqlCard } from '@/features/trace/cards/SqlCard'
import { ToolCard } from '@/features/trace/cards/ToolCard'
import { buildTimeline, type TimelineItem } from '@/features/trace/traceTimeline'
import type { TraceStep } from '@/features/trace/traceSteps'
import { useStickToBottom } from '@/hooks/useStickToBottom'

function TimelineEntry({ item }: { item: TimelineItem }) {
  switch (item.kind) {
    case 'plan':
      return <PlanStepCard step={item.step} planner={item.planner} plan={item.plan} />
    case 'retrieval':
      return <RetrievalCard step={item.step} hits={item.hits} />
    case 'retrieval_decision':
      return <RetrievalDecisionCard step={item.step} view={item.view} />
    case 'sql':
      return <SqlCard step={item.step} repairs={item.repairs} validated={item.validated} executed={item.executed} />
    case 'tool':
      return <ToolCard step={item.step} />
    case 'llm':
      return <LlmCallCard step={item.step} />
    case 'skipped':
      return <SkippedCard step={item.step} />
    case 'summary':
      return <SummaryCard step={item.step} />
    case 'cache':
      return <CacheCard step={item.step} />
    case 'critic_verdict':
      return <CriticVerdictCard step={item.step} />
    case 'critic_retry':
      return <CriticRetryCard step={item.step} />
    case 'guard':
      return <GuardCard step={item.step} />
    case 'memory':
      return <MemoryCard step={item.step} />
    case 'step':
      return <StepCard step={item.step} />
  }
}

interface TimelineTabProps {
  steps: TraceStep[]
  citations: Citation[]
  live: boolean
}

export function TimelineTab({ steps, citations, live }: TimelineTabProps) {
  const items = buildTimeline(steps, citations)
  const { containerRef, contentRef, handleScroll } = useStickToBottom<HTMLOListElement>()
  return (
    <div
      ref={containerRef}
      onScroll={handleScroll}
      role="log"
      aria-live={live ? 'polite' : 'off'}
      aria-label="Trace events"
      className="h-full overflow-y-auto"
    >
      <ol ref={contentRef} className="divide-y divide-trace-border border-b border-trace-border">
        {items.map((item) => (
          <TimelineEntry key={item.key} item={item} />
        ))}
      </ol>
    </div>
  )
}
