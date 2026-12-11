import { TriangleAlert } from 'lucide-react'
import { Badge, Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import { formatCount, formatDuration } from '@/features/trace/format'
import type { TraceStep } from '@/features/trace/traceSteps'
import { nodeLabel } from '@/features/trace/tones'

function num(value: unknown): number | null {
  return typeof value === 'number' ? value : null
}

function shortModel(model: unknown): string {
  return typeof model === 'string' ? model.replace(/:free$/, '') : 'unknown model'
}

export function LlmCallCard({ step }: { step: TraceStep }) {
  const output = step.output
  const requests = num(output.requests) ?? 0
  const retries = num(output.retries) ?? 0
  const prompt = num(output.prompt_tokens)
  const completion = num(output.completion_tokens)
  const kind = typeof output.kind === 'string' ? output.kind : 'chat'
  const tokens = prompt === null && completion === null ? 'tokens n/a' : `${formatCount(prompt ?? 0)} in · ${formatCount(completion ?? 0)} out`
  return (
    <StepCardFrame
      title={`LLM ${kind}${step.parent !== null ? ` · ${nodeLabel(step.parent)}` : ''}`}
      tone="synthesis"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="truncate font-medium">{shortModel(output.model)}</span>
          <Badge className="border-border bg-muted text-muted-foreground">{requests} req</Badge>
          {output.fallback === true && <Badge className="border-warning/40 bg-warning/10 text-warning"><TriangleAlert aria-hidden="true" />fallback</Badge>}
        </span>
      }
    >
      <Facts
        items={[
          ['Tier', String(output.tier ?? '—')],
          ['Model', shortModel(output.model)],
          ['First model', shortModel(output.first_model)],
          ['Tokens', tokens],
          ['Latency', formatDuration(num(output.latency_ms))],
          ['Requests spent', `${requests}${retries > 0 ? ` (${retries} ${retries === 1 ? 'retry' : 'retries'})` : ''}`],
          ...(num(output.cache_hits) !== null ? ([['Cache hits', String(output.cache_hits)]] as [string, string][]) : []),
          ...(typeof output.error === 'string' ? ([['Error', output.error]] as [string, string][]) : []),
        ]}
      />
    </StepCardFrame>
  )
}
