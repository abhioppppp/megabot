import { Gauge } from 'lucide-react'

import { clockTime, usedPercent } from '@/features/settings/quotaDisplay'
import { quotaWarningLevel, useQuota, type QuotaResponse } from '@/hooks/useQuota'
import { cn } from '@/lib/utils'

function isQuotaLow(quota: QuotaResponse): boolean {
  return quotaWarningLevel(quota) !== null
}

function QuotaCount({ quota }: { quota: QuotaResponse }) {
  return (
    <span className={cn('shrink-0 text-xs text-muted-foreground tabular-nums', isQuotaLow(quota) && 'text-destructive')}>
      {quota.remaining} of {quota.limit} left
    </span>
  )
}

function QuotaMeter({ quota }: { quota: QuotaResponse }) {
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
          className={cn('h-full rounded-full transition-[width] motion-slow', isQuotaLow(quota) ? 'bg-destructive' : 'aurora-gradient')}
          style={{ width: `${usedPercent(quota)}%` }}
        />
      </div>
      <p className="truncate text-2xs text-muted-foreground">Resets at {clockTime(quota.resets_at)}</p>
    </>
  )
}

export function QuotaBar() {
  const { data, isError } = useQuota()
  return (
    <section aria-label="Daily quota" className="grid min-w-0 gap-1.5">
      <div className="flex min-w-0 items-center justify-between gap-2">
        <h2 className="flex min-w-0 items-center gap-1.5 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          <Gauge className="size-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate">Quota today</span>
        </h2>
        {data !== undefined && <QuotaCount quota={data} />}
      </div>
      {data !== undefined ? (
        <QuotaMeter quota={data} />
      ) : (
        <p className="text-xs text-muted-foreground">{isError ? 'Quota unavailable' : 'Loading quota…'}</p>
      )}
    </section>
  )
}
