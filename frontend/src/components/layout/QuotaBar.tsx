import { Gauge } from 'lucide-react'

import { useQuota, type QuotaResponse } from '@/hooks/useQuota'
import { cn } from '@/lib/utils'

const LOW_QUOTA_THRESHOLD = 5

function resetTime(resetsAt: string): string {
  return new Date(resetsAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function usedPercent(quota: QuotaResponse): number {
  if (quota.limit <= 0) {
    return 100
  }
  return Math.min(100, Math.round((quota.used / quota.limit) * 100))
}

function QuotaMeter({ quota }: { quota: QuotaResponse }) {
  const isLow = quota.remaining < LOW_QUOTA_THRESHOLD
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
          className={cn('h-full rounded-full transition-[width] duration-500', isLow ? 'bg-destructive' : 'aurora-gradient')}
          style={{ width: `${usedPercent(quota)}%` }}
        />
      </div>
      <p className="flex justify-between text-xs text-muted-foreground">
        <span className={cn('tabular-nums', isLow && 'text-destructive')}>
          {quota.remaining} of {quota.limit} left
        </span>
        <span>resets {resetTime(quota.resets_at)}</span>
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
