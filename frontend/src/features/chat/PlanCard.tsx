import { Ban, Route } from 'lucide-react'

import { SkeletonBlock } from '@/components/kit/Skeleton'
import type { DroppedPart, PlanPart, PlanView } from '@/features/trace/planView'
import { PART_LABEL, PART_TONE, ROUTE_LABEL, ROUTE_STYLE, TONE_CHIP } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

interface PlanCardProps {
  plan: PlanView | null
  running: boolean
}

const CAPTION_CLASS = 'text-2xs font-semibold tracking-[0.14em] text-muted-foreground uppercase'

function PartChip({ part }: { part: PlanPart }) {
  return (
    <span className={cn('rounded-full border px-2 py-0.5 text-2xs', TONE_CHIP[PART_TONE[part]])}>{PART_LABEL[part]}</span>
  )
}

function DroppedRow({ dropped }: { dropped: DroppedPart }) {
  return (
    <li
      aria-label={`${PART_LABEL[dropped.part]} dropped: ${dropped.reason}`}
      className="flex min-w-0 items-baseline gap-2 text-xs text-muted-foreground"
    >
      <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-dashed border-white/15 px-2 py-0.5 text-2xs line-through decoration-white/30">
        <Ban className="size-3" aria-hidden="true" />
        {PART_LABEL[dropped.part]}
      </span>
      <span className="min-w-0 truncate opacity-80" title={dropped.reason}>
        {dropped.reason}
      </span>
    </li>
  )
}

function PlanSkeleton() {
  return (
    <div className="grid gap-2">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Route className="size-3.5 text-violet-soft" aria-hidden="true" />
        Planning how to answer…
      </div>
      <div className="flex items-center gap-1.5">
        <SkeletonBlock className="h-4 w-16 rounded-full" />
        <SkeletonBlock className="h-4 w-20 rounded-full" />
        <SkeletonBlock className="h-3 w-40 rounded-full" />
      </div>
    </div>
  )
}

function PlanSummary({ plan }: { plan: PlanView }) {
  const combines = plan.parts.length > 1
  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        <span className={cn(CAPTION_CLASS, 'mr-0.5')}>Plan</span>
        <span
          data-testid="route-pill"
          className={cn('rounded-full border px-2 py-0.5 text-2xs font-semibold', ROUTE_STYLE[plan.route])}
        >
          {ROUTE_LABEL[plan.route]}
        </span>
        {combines && (
          <>
            <span className="ml-1 text-2xs text-muted-foreground">Combines</span>
            {plan.parts.map((part) => (
              <PartChip key={part} part={part} />
            ))}
          </>
        )}
      </div>
      {plan.reason !== '' && (
        <p className="line-clamp-2 text-xs text-muted-foreground" title={plan.reason}>
          {plan.reason}
        </p>
      )}
      {plan.dropped.length > 0 && (
        <ul aria-label="Dropped parts" className="grid gap-1">
          {plan.dropped.map((dropped) => (
            <DroppedRow key={dropped.part} dropped={dropped} />
          ))}
        </ul>
      )}
    </>
  )
}

export function PlanCard({ plan, running }: PlanCardProps) {
  if (plan === null && !running) {
    return null
  }
  return (
    <section
      aria-label="Plan"
      aria-busy={running}
      className="glass grid min-h-[3.25rem] gap-2 overflow-hidden rounded-xl px-3.5 py-2.5"
    >
      {plan === null ? <PlanSkeleton /> : <PlanSummary plan={plan} />}
      {running && <div className="shimmer-track h-0.5 rounded-full" role="presentation" />}
    </section>
  )
}
