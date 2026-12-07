import type { Citation } from '@/features/chat/chatApi'
import { SkippedCard, StepCard, SummaryCard } from '@/features/trace/cards/GenericStepCards'
import { LlmCallCard } from '@/features/trace/cards/LlmCallCard'
import { PlanStepCard } from '@/features/trace/cards/PlanStepCard'
import { RetrievalCard } from '@/features/trace/cards/RetrievalCard'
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
  const version = live ? `${steps.length}:${steps.filter((step) => step.status === 'running').length}` : 'static'
  const { containerRef, handleScroll } = useStickToBottom(version)
  return (
    <div ref={containerRef} onScroll={handleScroll} className="h-full overflow-y-auto px-3 py-3">
      <ol role="log" aria-live="polite" aria-label="Trace events" className="grid gap-1.5">
        {items.map((item) => (
          <TimelineEntry key={item.key} item={item} />
        ))}
      </ol>
    </div>
  )
}
