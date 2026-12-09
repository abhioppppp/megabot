import { Lightbulb } from 'lucide-react'
import { useEffect, useState } from 'react'

import { StatusBadge } from '@/components/kit/Badge'
import { SkeletonBlock } from '@/components/kit/Skeleton'
import { ErrorState } from '@/components/kit/States'
import { Surface, SurfaceTitle } from '@/components/kit/Surface'
import { clockTime, timeUntil, usedPercent } from '@/features/settings/quotaDisplay'
import { quotaWarningLevel, useQuota, type QuotaResponse } from '@/hooks/useQuota'
import { cn } from '@/lib/utils'

const CLOCK_TICK_MS = 30_000

const SAVING_TIPS: readonly string[] = [
  'Every model call counts, embeddings included, and all free models share the same daily limit.',
  'With CACHE_ENABLED on, asking the same question again is answered from the answer cache without a model call.',
  'Text that was embedded before, such as a file uploaded again, reuses its stored embeddings.',
  'Optional model steps, such as the answer critic, stay off unless they are turned on in .env.',
  'Check the Features tab to see which optional steps are on right now.',
]

function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), CLOCK_TICK_MS)
    return () => window.clearInterval(timer)
  }, [])
  return now
}

function StatTile({ label, value, hint, alert = false }: { label: string; value: string; hint?: string; alert?: boolean }) {
  return (
    <Surface padding="sm" className="grid gap-1">
      <dt className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">{label}</dt>
      <dd className={cn('font-heading text-2xl font-semibold tabular-nums', alert ? 'text-destructive' : 'text-foreground')}>
        {value}
      </dd>
      {hint !== undefined ? <dd className="text-2xs text-muted-foreground">{hint}</dd> : null}
    </Surface>
  )
}

function WarningBadge({ quota }: { quota: QuotaResponse }) {
  const level = quotaWarningLevel(quota)
  if (level === 'exhausted') {
    return <StatusBadge tone="error">Used up for today</StatusBadge>
  }
  if (level === 'low') {
    return <StatusBadge tone="warning">Running low</StatusBadge>
  }
  return <StatusBadge tone="success">Plenty left</StatusBadge>
}

function QuotaOverview({ quota }: { quota: QuotaResponse }) {
  const now = useNow()
  const level = quotaWarningLevel(quota)
  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-2 gap-3 @2xl:grid-cols-4">
        <StatTile label="Used" value={String(quota.used)} hint="model requests today" />
        <StatTile label="Remaining" value={String(quota.remaining)} alert={level !== null} />
        <StatTile label="Daily limit" value={String(quota.limit)} />
        <StatTile label="Resets" value={clockTime(quota.resets_at)} hint={timeUntil(quota.resets_at, now)} />
      </dl>
      <Surface className="grid gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <SurfaceTitle>Today's usage</SurfaceTitle>
          <WarningBadge quota={quota} />
        </div>
        <div
          role="progressbar"
          aria-label="Daily model requests used"
          aria-valuemin={0}
          aria-valuemax={quota.limit}
          aria-valuenow={quota.used}
          aria-valuetext={`${quota.used} of ${quota.limit} used`}
          className="h-2.5 overflow-hidden rounded-full bg-white/10"
        >
          <div
            className={cn('h-full rounded-full transition-[width] motion-slow', level !== null ? 'bg-destructive' : 'aurora-gradient')}
            style={{ width: `${usedPercent(quota)}%` }}
          />
        </div>
        <p className="text-xs text-muted-foreground tabular-nums">
          {usedPercent(quota)}% used. OpenRouter also allows at most 20 requests a minute.
        </p>
      </Surface>
    </div>
  )
}

function SavingTips() {
  return (
    <section aria-labelledby="quota-tips" className="grid gap-2">
      <h2 id="quota-tips" className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
        <Lightbulb className="size-3.5" aria-hidden="true" />
        How to make it last
      </h2>
      <ul className="grid gap-1.5 text-xs text-muted-foreground">
        {SAVING_TIPS.map((tip) => (
          <li key={tip} className="flex gap-2">
            <span className="mt-1.5 size-1 shrink-0 rounded-full bg-violet-soft" aria-hidden="true" />
            {tip}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function QuotaTab() {
  const { data, isPending, isError, refetch, isRefetching } = useQuota()
  return (
    <div className="@container grid gap-5">
      {isPending ? (
        <SkeletonBlock className="h-40" />
      ) : isError ? (
        <ErrorState
          title="Could not load the quota"
          message="The server did not return today's usage."
          onRetry={() => void refetch()}
          retrying={isRefetching}
        />
      ) : (
        <QuotaOverview quota={data} />
      )}
      <SavingTips />
    </div>
  )
}
