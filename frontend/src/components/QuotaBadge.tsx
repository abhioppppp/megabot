import { Gauge } from 'lucide-react'

import { useQuota, type QuotaResponse } from '@/hooks/useQuota'
import { cn } from '@/lib/utils'

const LOW_QUOTA_THRESHOLD = 5

function describeReset(resetsAt: string): string {
  const resetTime = new Date(resetsAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return `Daily OpenRouter requests left. Resets at ${resetTime} (midnight UTC).`
}

function QuotaValue({ quota }: { quota: QuotaResponse }) {
  const isLow = quota.remaining < LOW_QUOTA_THRESHOLD
  return (
    <span
      title={describeReset(quota.resets_at)}
      className={cn(
        'rounded-md px-1.5 py-0.5 font-medium tabular-nums',
        isLow ? 'bg-destructive/10 text-destructive' : 'bg-muted text-foreground',
      )}
    >
      {quota.remaining}/{quota.limit}
    </span>
  )
}

export function QuotaBadge() {
  const { data, isError } = useQuota()

  return (
    <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
      <span className="flex items-center gap-1.5">
        <Gauge className="size-3.5" />
        Quota
      </span>
      {data !== undefined ? <QuotaValue quota={data} /> : <span>{isError ? 'unavailable' : '…'}</span>}
    </div>
  )
}
