import { Badge } from '@/features/trace/cards/StepCardFrame'
import { type DecisionView, fallbackText, percent } from '@/features/trace/decisionView'
import { ROUTE_LABEL, ROUTE_STYLE } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

function ProbabilityRow({ label, value, chosen }: { label: string; value: number; chosen: boolean }) {
  return (
    <li className="grid grid-cols-[5.5rem_1fr_2.75rem] items-center gap-2" aria-label={`${label} ${percent(value)}`}>
      <span className={cn('truncate', chosen ? 'font-medium text-foreground' : 'text-muted-foreground')}>{label}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-muted" role="presentation">
        <span className={cn('block h-full rounded-full', chosen ? 'bg-primary' : 'bg-muted-foreground/40')} style={{ width: `${Math.round(value * 100)}%` }} />
      </span>
      <span className="text-right tabular-nums text-muted-foreground">{percent(value)}</span>
    </li>
  )
}

function HintRow({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="flex items-baseline justify-between gap-2">
      <span className="text-muted-foreground">{label}</span>
      <span className="tabular-nums">{percent(value)}</span>
    </div>
  )
}

export function DecisionFacts({ decision }: { decision: DecisionView }) {
  return (
    <div className="grid gap-2" data-testid="decision-facts">
      <div className="flex flex-wrap items-center gap-1.5">
        {decision.agent !== null ? (
          <Badge className={ROUTE_STYLE[decision.agent]}>{ROUTE_LABEL[decision.agent]}</Badge>
        ) : (
          <span className="text-muted-foreground">no agent chosen</span>
        )}
        {decision.model !== null && <span className="truncate text-muted-foreground">{decision.model}</span>}
      </div>
      {decision.options.length > 0 && (
        <ul aria-label="Agent probabilities" className="grid gap-1">
          {decision.options.map((option) => (
            <ProbabilityRow key={option.agent} label={ROUTE_LABEL[option.agent]} value={option.probability} chosen={option.agent === decision.agent} />
          ))}
        </ul>
      )}
      <div className="grid gap-0.5">
        <HintRow label="Needs rewrite" value={decision.needsRewrite} />
        <HintRow label="Multi-hop" value={decision.multiHop} />
        <HintRow label="Injection risk" value={decision.guard} />
        {decision.documentsFirst !== null && <HintRow label="Documents first" value={decision.documentsFirst} />}
      </div>
      <p data-testid="decision-fallback">
        <span className="text-muted-foreground">LLM planner: </span>
        {decision.fallbackUsed ? `ran because ${fallbackText(decision)}` : fallbackText(decision)}
      </p>
    </div>
  )
}
