import { Gauge } from 'lucide-react'

import { clockTime, usedPercent } from '@/features/settings/quotaDisplay'
import { quotaWarningLevel, useQuota, type QuotaResponse } from '@/hooks/useQuota'
import { cn } from '@/lib/utils'

function QuotaMeter({ quota }: { quota: QuotaResponse }) {
  const isLow = quotaWarningLevel(quota) !== null
  return (
    <>
      <div
        role="progressbar"
        aria-label="Daily model requests used"
        aria-valuemin={0}
        aria-valuemax={quota.limit}
        aria-valuenow={quota.used}
        aria-valuetext={`${quota.used} of ${quota.limit} used`}
        className="h-1.5 overflow-hidden rounded-full bg-white/10"
      >
        <div
          className={cn('h-full rounded-full transition-[width] motion-slow', isLow ? 'bg-destructive' : 'aurora-gradient')}
          style={{ width: `${usedPercent(quota)}%` }}
        />
      </div>
      <p className="flex justify-between text-xs text-muted-foreground">
        <span className={cn('tabular-nums', isLow && 'text-destructive')}>
          {quota.remaining} of {quota.limit} left
        </span>
        <span>resets {clockTime(quota.resets_at)}</span>
      </p>
    </>
  )
}

export function QuotaBar() {
  const { data, isError } = useQuota()
  return (
    <section aria-label="Daily quota" className="grid gap-1.5">
      <h2 className="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
        <Gauge className="size-3.5" aria-hidden="true" />
        Quota today
      </h2>
      {data !== undefined ? (
        <QuotaMeter quota={data} />
      ) : (
        <p className="text-xs text-muted-foreground">{isError ? 'Quota unavailable' : 'Loading quota…'}</p>
      )}
    </section>
  )
}
