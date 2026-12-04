import { Ban, Route } from 'lucide-react'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { DroppedPart, PlanView } from '@/features/trace/planView'
import { PART_LABEL, PART_TONE, ROUTE_LABEL, ROUTE_STYLE, TONE_CHIP } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

interface PlanCardProps {
  plan: PlanView | null
  running: boolean
}

function DroppedChip({ dropped }: { dropped: DroppedPart }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <span
            tabIndex={0}
            aria-label={`${PART_LABEL[dropped.part]} dropped: ${dropped.reason}`}
            className="inline-flex items-center gap-1 rounded-full border border-dashed border-white/20 px-2 py-0.5 text-[0.7rem] text-muted-foreground line-through decoration-white/30 focus-visible:outline-2"
          />
        }
      >
        <Ban className="size-3" aria-hidden="true" />
        {PART_LABEL[dropped.part]}
      </TooltipTrigger>
      <TooltipContent className="max-w-xs">Dropped: {dropped.reason}</TooltipContent>
    </Tooltip>
  )
}

function PlanSkeleton() {
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <Route className="size-3.5 text-violet-soft" aria-hidden="true" />
      Planning how to answer…
    </div>
  )
}

export function PlanCard({ plan, running }: PlanCardProps) {
  if (plan === null && !running) {
    return null
  }
  return (
    <section aria-label="Plan" className="glass grid gap-2 overflow-hidden rounded-xl px-3.5 py-2.5">
      {plan === null ? (
        <PlanSkeleton />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-0.5 text-[0.68rem] font-semibold tracking-[0.14em] text-muted-foreground uppercase">Plan</span>
            <span
              data-testid="route-pill"
              className={cn('rounded-full border px-2 py-0.5 text-[0.7rem] font-semibold', ROUTE_STYLE[plan.route])}
            >
              {ROUTE_LABEL[plan.route]}
            </span>
            {plan.parts.length > 1 &&
              plan.parts.map((part) => (
                <span key={part} className={cn('rounded-full border px-2 py-0.5 text-[0.7rem]', TONE_CHIP[PART_TONE[part]])}>
                  {PART_LABEL[part]}
                </span>
              ))}
            {plan.dropped.map((dropped) => (
              <DroppedChip key={dropped.part} dropped={dropped} />
            ))}
          </div>
          {plan.reason !== '' && <p className="line-clamp-1 text-xs text-muted-foreground" title={plan.reason}>{plan.reason}</p>}
        </>
      )}
      {running && <div className="shimmer-track h-0.5 rounded-full" role="presentation" />}
    </section>
  )
}
