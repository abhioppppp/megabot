import { TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

import { formatCount, formatDuration } from '@/features/trace/format'
import type { CostSummary } from '@/features/trace/traceCost'
import { TONE_FILL } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

function StatTile({ label, value, detail }: { label: string; value: ReactNode; detail?: string }) {
  return (
    <div className="rounded-lg border border-trace-border bg-tint/[0.02] px-3 py-2.5">
      <p className="text-3xs text-muted-foreground">{label}</p>
      <p className="mt-1 font-heading text-xl font-semibold text-foreground tabular-nums">{value}</p>
      {detail !== undefined && <p className="mt-0.5 text-3xs text-muted-foreground">{detail}</p>}
    </div>
  )
}

function NodeTimeBars({ cost }: { cost: CostSummary }) {
  const longest = Math.max(...cost.nodeTimes.map((node) => node.durationMs), 1)
  if (cost.nodeTimes.length === 0) {
    return <p className="text-xs text-muted-foreground">No node timings recorded.</p>
  }
  return (
    <ul className="grid gap-[2px]" aria-label="Time per node">
      {cost.nodeTimes.map((node) => (
        <li key={node.id} className="grid grid-cols-[4.5rem_minmax(0,1fr)_4rem] items-center gap-2 py-1" title={`${node.label}: ${node.durationMs} ms`}>
          <span className="truncate text-xs text-foreground">{node.label}</span>
          <span className="h-2.5 rounded-r bg-tint/[0.04]">
            <span
              className={cn('block h-full rounded-r-[4px]', TONE_FILL[node.tone])}
              style={{ width: `${Math.max(2, (node.durationMs / longest) * 100)}%` }}
            />
          </span>
          <span className="text-right text-xs text-foreground tabular-nums">{formatDuration(node.durationMs)}</span>
        </li>
      ))}
    </ul>
  )
}

export function CostTab({ cost }: { cost: CostSummary }) {
  return (
    <div className="grid h-full content-start gap-4 overflow-y-auto px-4 py-4">
      {!cost.recorded && (
        <p className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-warning">
          <TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          Requests and tokens were not recorded for this answer. It was saved before cost tracking existed.
        </p>
      )}
      <div className="grid grid-cols-2 gap-2">
        <StatTile
          label="Requests"
          value={cost.recorded ? formatCount(cost.requests) : 'not recorded'}
          detail={cost.recorded ? `${cost.llmCalls} LLM ${cost.llmCalls === 1 ? 'call' : 'calls'}` : undefined}
        />
        <StatTile
          label="Tokens"
          value={cost.recorded ? formatCount(cost.totalTokens) : 'not recorded'}
          detail={cost.recorded ? `${formatCount(cost.promptTokens)} in · ${formatCount(cost.completionTokens)} out` : undefined}
        />
        <StatTile label="Duration" value={formatDuration(cost.durationMs)} />
        <StatTile
          label="Quota left"
          value={cost.quotaRemaining === null ? 'not recorded' : formatCount(cost.quotaRemaining)}
          detail={cost.quotaRemaining === null ? undefined : 'requests today, after this run'}
        />
      </div>
      <section aria-labelledby="time-per-node" className="grid gap-2">
        <h3 id="time-per-node" className="text-3xs text-muted-foreground">Time per node</h3>
        <NodeTimeBars cost={cost} />
      </section>
    </div>
  )
}
