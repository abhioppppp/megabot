import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import { Badge, Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import { formatDuration } from '@/features/trace/format'
import type { TraceStep } from '@/features/trace/traceSteps'

interface SqlCardProps {
  step: TraceStep
  repairs: TraceStep[]
  validated: TraceStep | null
  executed: TraceStep | null
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function finalSql({ step, repairs, validated }: SqlCardProps): string | null {
  return text(validated?.output.sql) ?? text(repairs.at(-1)?.output.sql) ?? text(step.output.sql) ?? text(validated?.input.sql)
}

function ValidationBadge({ validated }: { validated: TraceStep | null }) {
  if (validated === null) {
    return <Badge className="border-tint/15 text-muted-foreground">not validated</Badge>
  }
  if (validated.status === 'running') {
    return <Badge className="border-primary/40 bg-primary/10 text-primary">validating</Badge>
  }
  if (validated.status === 'done') {
    return <Badge className="border-green/40 bg-green/10 text-green">valid SELECT</Badge>
  }
  return <Badge className="border-destructive/40 bg-destructive/10 text-destructive">rejected</Badge>
}

function lastStatus(props: SqlCardProps): TraceStep['status'] {
  const steps = [props.step, ...props.repairs, props.validated, props.executed].filter((item): item is TraceStep => item !== null)
  if (steps.some((item) => item.status === 'running')) return 'running'
  return steps.at(-1)?.status ?? props.step.status
}

export function SqlCard(props: SqlCardProps) {
  const { step, repairs, validated, executed } = props
  const sql = finalSql(props)
  const rows = executed?.output.rows
  const error = text(executed?.output.error) ?? text(validated?.output.error) ?? text(repairs.at(-1)?.output.error) ?? text(step.output.error)
  const declined = step.output.answerable === false ? text(step.output.explanation) : null
  const total = [step, ...repairs, validated, executed].reduce((sum, item) => sum + (item?.durationMs ?? 0), 0)
  return (
    <StepCardFrame
      title="SQL"
      tone="data"
      status={lastStatus(props)}
      at={step.startedAt}
      durationMs={total}
      defaultExpanded
      summary={
        <span className="flex flex-wrap items-center gap-1.5">
          <ValidationBadge validated={validated} />
          {typeof rows === 'number' && <span>{rows} {rows === 1 ? 'row' : 'rows'}</span>}
          {repairs.length > 0 && <span className="inline-flex items-center gap-1 text-warning"><TriangleAlert className="size-3" aria-hidden="true" />{repairs.length} repair{repairs.length === 1 ? '' : 's'}</span>}
        </span>
      }
    >
      <div className="grid gap-2">
        {sql !== null && (
          <pre className="overflow-x-auto rounded-md border border-trace-border bg-well p-2 text-2xs leading-relaxed whitespace-pre-wrap text-route-data">
            <code>{sql}</code>
          </pre>
        )}
        <Facts
          items={[
            ['Rows returned', typeof rows === 'number' ? `${rows}${executed?.output.truncated === true ? ' (truncated)' : ''}` : '—'],
            ['Query time', typeof executed?.output.elapsed_ms === 'number' ? formatDuration(executed.output.elapsed_ms) : '—'],
            ['Repair attempts', String(repairs.length)],
            ...(declined !== null ? ([['Declined', declined]] as [string, string][]) : []),
            ...(error !== null ? ([['Error', <span key="error" className="text-destructive">{error}</span>]] as [string, ReactNode][]) : []),
          ]}
        />
      </div>
    </StepCardFrame>
  )
}
