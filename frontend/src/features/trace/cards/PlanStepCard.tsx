import type { ReactNode } from 'react'

import { DecisionFacts } from '@/features/trace/cards/DecisionFacts'
import { Badge, Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import type { PlanView } from '@/features/trace/planView'
import type { TraceStep } from '@/features/trace/traceSteps'
import { PART_LABEL, ROUTE_LABEL, ROUTE_STYLE } from '@/features/trace/tones'

const SOURCE_LABEL: Record<string, string> = {
  planner: 'planner model',
  rules: 'rules (no model call)',
  manual: 'your chosen mode',
  fallback: 'fallback rules',
  decision: 'decision model',
}

export function PlanStepCard({ step, planner, plan }: { step: TraceStep; planner: TraceStep | null; plan: PlanView }) {
  const status = planner?.status === 'running' ? 'running' : step.status
  return (
    <StepCardFrame
      title="Plan"
      tone="planner"
      status={status}
      at={planner?.startedAt ?? step.startedAt}
      durationMs={planner?.durationMs ?? null}
      defaultExpanded
      summary={
        <span className="flex flex-wrap items-center gap-1.5">
          <Badge className={ROUTE_STYLE[plan.route]}>{ROUTE_LABEL[plan.route]}</Badge>
          <span className="text-muted-foreground">{plan.reason}</span>
        </span>
      }
    >
      <Facts
        items={[
          ['Intent', plan.intent || '—'],
          ['Route', `${ROUTE_LABEL[plan.route]}${plan.parts.length > 0 ? ` (${plan.parts.map((part) => PART_LABEL[part]).join(' + ')})` : ''}`],
          ['Retrieval mode', `${plan.mode} · decided by ${SOURCE_LABEL[plan.source] ?? plan.source}${plan.documentsFirst ? ' · documents first' : ''}`],
          ['Rewritten query', plan.rewrittenQuery || 'unchanged'],
          ['Reason', plan.reason || '—'],
          [
            'Safety',
            plan.safe ? (
              <Badge className="border-green/40 bg-green/10 text-green">safe</Badge>
            ) : (
              <Badge className="border-destructive/40 bg-destructive/10 text-destructive">refused</Badge>
            ),
          ],
          [
            'Dropped parts',
            plan.dropped.length === 0 ? 'none' : (
              <ul className="grid gap-0.5">
                {plan.dropped.map((dropped) => (
                  <li key={dropped.part}>
                    <span className="text-muted-foreground line-through">{PART_LABEL[dropped.part]}</span> {dropped.reason}
                  </li>
                ))}
              </ul>
            ),
          ],
          ...(plan.decision !== null ? ([['Decision', <DecisionFacts key="decision" decision={plan.decision} />]] as [string, ReactNode][]) : []),
          ...(plan.fallbackUsed ? ([['Fallback', plan.plannerError ?? 'planner reply was unusable']] as [string, string][]) : []),
        ]}
      />
    </StepCardFrame>
  )
}
