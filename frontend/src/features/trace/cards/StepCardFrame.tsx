import { AlertCircle, CheckCircle2, ChevronRight, CircleDashed, CircleSlash, Loader2 } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'

import { formatClock, formatDuration } from '@/features/trace/format'
import type { RouteTone } from '@/features/trace/traceGraph'
import type { StepStatus } from '@/features/trace/traceSteps'
import { TONE_TEXT } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

const STATUS_ICON: Record<StepStatus, ReactNode> = {
  running: <Loader2 className="size-3.5 animate-spin text-amber" aria-hidden="true" />,
  done: <CheckCircle2 className="size-3.5 text-green" aria-hidden="true" />,
  error: <AlertCircle className="size-3.5 text-destructive" aria-hidden="true" />,
  skipped: <CircleSlash className="size-3.5 text-muted-foreground" aria-hidden="true" />,
  incomplete: <CircleDashed className="size-3.5 text-amber" aria-hidden="true" />,
}

const STATUS_TEXT: Record<StepStatus, string> = {
  running: 'running',
  done: 'done',
  error: 'error',
  skipped: 'skipped',
  incomplete: 'no end event',
}

interface StepCardFrameProps {
  title: string
  tone: RouteTone
  status: StepStatus
  at: number | null
  durationMs: number | null
  summary?: ReactNode
  children?: ReactNode
  defaultExpanded?: boolean
}

export function StepCardFrame({ title, tone, status, at, durationMs, summary, children, defaultExpanded = false }: StepCardFrameProps) {
  const [expanded, setExpanded] = useState(defaultExpanded)
  const bodyId = useId()
  const expandable = children !== undefined && children !== null && children !== false
  return (
    <li className="trace-fade-in rounded-lg border border-trace-border bg-white/[0.02]">
      <div className="flex items-start gap-2 px-3 py-2">
        <span className="mt-0.5 w-[4.6rem] shrink-0 text-[0.68rem] text-muted-foreground tabular-nums">{formatClock(at)}</span>
        <span className="mt-0.5 shrink-0" title={STATUS_TEXT[status]}>
          {STATUS_ICON[status]}
          <span className="sr-only">{STATUS_TEXT[status]}</span>
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className={cn('truncate text-xs font-semibold', TONE_TEXT[tone])}>{title}</span>
            <span className="ml-auto shrink-0 text-[0.68rem] text-muted-foreground tabular-nums">
              {status === 'skipped' ? 'skipped' : formatDuration(durationMs)}
            </span>
          </div>
          {summary !== undefined && <div className="mt-0.5 text-[0.72rem] break-words text-foreground/85">{summary}</div>}
        </div>
        {expandable && (
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
            aria-controls={bodyId}
            aria-label={`${expanded ? 'Collapse' : 'Expand'} ${title}`}
            className="-mr-1 shrink-0 rounded p-0.5 text-muted-foreground hover:bg-white/5 hover:text-foreground"
          >
            <ChevronRight className={cn('size-3.5 transition-transform', expanded && 'rotate-90')} aria-hidden="true" />
          </button>
        )}
      </div>
      {expandable && expanded && (
        <div id={bodyId} className="border-t border-trace-border px-3 py-2 text-[0.72rem]">
          {children}
        </div>
      )}
    </li>
  )
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[minmax(0,7rem)_minmax(0,1fr)] gap-x-3 gap-y-1">
      {items.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Badge({ className, children }: { className: string; children: ReactNode }) {
  return <span className={cn('inline-flex items-center rounded border px-1.5 py-px text-[0.66rem] font-medium', className)}>{children}</span>
}
