import { RefreshCw } from 'lucide-react'

import { StatusBadge, type StatusTone } from '@/components/kit/Badge'
import { Button } from '@/components/kit/Button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { clockTime } from '@/features/settings/quotaDisplay'
import { useIntegrations } from '@/features/settings/settingsApi'
import { statusSummary, systemChecks, type CheckState, type SystemCheck } from '@/features/shell/systemChecks'
import { useHealth } from '@/hooks/useHealth'
import { cn } from '@/lib/utils'

const DOT_COLORS: Record<CheckState, string> = {
  ok: 'bg-green',
  error: 'bg-destructive',
  off: 'bg-muted-foreground/40',
  checking: 'bg-muted-foreground/40 animate-pulse',
}

const STATE_BADGES: Record<CheckState, { tone: StatusTone; label: string }> = {
  ok: { tone: 'success', label: 'Working' },
  error: { tone: 'error', label: 'Problem' },
  off: { tone: 'neutral', label: 'Off' },
  checking: { tone: 'pending', label: 'Checking' },
}

function useSystemStatus() {
  const health = useHealth()
  const integrations = useIntegrations()
  const checks = systemChecks({
    health: health.data,
    healthFailed: health.isError,
    integrations: integrations.data?.integrations,
    integrationsFailed: integrations.isError,
  })
  const checkedAt = Math.max(health.dataUpdatedAt, health.errorUpdatedAt, integrations.dataUpdatedAt, integrations.errorUpdatedAt)
  const isChecking = health.isFetching || integrations.isFetching

  function checkNow() {
    void health.refetch()
    void integrations.refetch()
  }

  return { checks, checkedAt, isChecking, checkNow }
}

function StatusDot({ state }: { state: CheckState }) {
  return <span aria-hidden="true" className={cn('size-1.5 shrink-0 rounded-full', DOT_COLORS[state])} />
}

function CheckRow({ check }: { check: SystemCheck }) {
  const badge = STATE_BADGES[check.state]
  return (
    <li className="grid gap-0.5 py-2">
      <div className="flex items-center gap-2">
        <StatusDot state={check.state} />
        <span className="text-sm font-medium text-foreground">{check.label}</span>
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{check.description}</span>
        <StatusBadge tone={badge.tone} showIcon={false}>
          {badge.label}
        </StatusBadge>
      </div>
      {check.detail !== null ? <p className="pl-3.5 text-xs break-words text-muted-foreground">{check.detail}</p> : null}
    </li>
  )
}

export function SystemStatus() {
  const { checks, checkedAt, isChecking, checkNow } = useSystemStatus()
  const summary = statusSummary(checks)
  return (
    <Popover>
      <PopoverTrigger
        className="flex w-fit items-center gap-3 rounded-md px-1 py-0.5 text-xs text-muted-foreground transition-colors motion-fast hover:bg-tint/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:outline-none"
      >
        <span className="sr-only">System status: {summary}.</span>
        {checks.map((check) => (
          <span key={check.id} className="flex items-center gap-1">
            <StatusDot state={check.state} />
            {check.label}
          </span>
        ))}
      </PopoverTrigger>
      <PopoverContent side="top" align="start" className="w-80 rounded-lg border-glass-border p-3 shadow-float">
        <div className="flex items-center justify-between gap-2">
          <p className="font-heading text-sm font-semibold">System status</p>
          <span className="text-xs text-muted-foreground">{summary}</span>
        </div>
        <ul aria-label="System checks" className="mt-1 divide-y divide-border/60">
          {checks.map((check) => (
            <CheckRow key={check.id} check={check} />
          ))}
        </ul>
        <div className="mt-2 flex items-center justify-between gap-2 border-t border-border/60 pt-2">
          <span className="text-xs text-muted-foreground tabular-nums">
            {checkedAt > 0 ? `Last checked ${clockTime(checkedAt, true)}` : 'Not checked yet'}
          </span>
          <Button variant="ghost" size="xs" onClick={checkNow} loading={isChecking}>
            {isChecking ? null : <RefreshCw aria-hidden="true" />}
            Check now
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  )
}
