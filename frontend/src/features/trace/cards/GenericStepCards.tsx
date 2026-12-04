import { Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import { describeValue, formatCount, formatDuration } from '@/features/trace/format'
import type { TraceStep } from '@/features/trace/traceSteps'
import { nodeLabel, nodeTone } from '@/features/trace/tones'

const HIDDEN_FIELDS: ReadonlySet<string> = new Set(['top_hits', 'sources', 'order', 'columns', 'scores'])
const MAX_FACTS = 8

function facts(step: TraceStep): [string, string][] {
  const merged = { ...step.input, ...step.output }
  return Object.entries(merged)
    .filter(([key]) => !HIDDEN_FIELDS.has(key))
    .slice(0, MAX_FACTS)
    .map(([key, value]) => [key.replace(/_/g, ' '), describeValue(value)])
}

function headline(step: TraceStep): string | undefined {
  const output = step.output
  if (typeof output.error === 'string') return output.error
  if (typeof output.skipped === 'string') return output.skipped
  if (typeof output.reason === 'string' && output.reason !== '') return output.reason
  return undefined
}

export function StepCard({ step }: { step: TraceStep }) {
  const items = facts(step)
  return (
    <StepCardFrame
      title={nodeLabel(step.node)}
      tone={nodeTone(step.node)}
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={headline(step)}
    >
      {items.length > 0 ? <Facts items={items} /> : undefined}
    </StepCardFrame>
  )
}

export function SkippedCard({ step }: { step: TraceStep }) {
  return (
    <StepCardFrame
      title={`${nodeLabel(step.node)} skipped`}
      tone={nodeTone(step.node)}
      status="skipped"
      at={step.startedAt}
      durationMs={null}
      summary={describeValue(step.output.reason)}
    />
  )
}

function num(value: unknown): number {
  return typeof value === 'number' ? value : 0
}

export function SummaryCard({ step }: { step: TraceStep }) {
  const output = step.output
  return (
    <StepCardFrame
      title="Run summary"
      tone="synthesis"
      status={step.status}
      at={step.endedAt}
      durationMs={step.durationMs}
      summary={`${num(output.requests)} requests · ${formatCount(num(output.total_tokens))} tokens · ${String(output.status ?? 'ok')}`}
    >
      <Facts
        items={[
          ['Route', describeValue(output.route)],
          ['Requests spent', String(num(output.requests))],
          ['LLM calls', String(num(output.llm_calls))],
          ['Tokens', `${formatCount(num(output.prompt_tokens))} in · ${formatCount(num(output.completion_tokens))} out`],
          ['Total time', formatDuration(typeof output.duration_ms === 'number' ? output.duration_ms : null)],
          ['Quota left', describeValue(output.quota_remaining)],
        ]}
      />
    </StepCardFrame>
  )
}
