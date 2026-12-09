import { Activity, PanelRightClose } from 'lucide-react'
import { lazy, Suspense, useId, useState, type KeyboardEvent } from 'react'

import { IconButton } from '@/components/kit/Button'
import { SkeletonBlock } from '@/components/kit/Skeleton'
import { CostTab } from '@/features/trace/CostTab'
import { formatDuration, shortRunId } from '@/features/trace/format'
import { TimelineTab } from '@/features/trace/TimelineTab'
import { costSummary } from '@/features/trace/traceCost'
import { deriveRunStatus, runDurationMs, type RunStatus } from '@/features/trace/traceSteps'
import { useRun, useRunSteps } from '@/features/trace/useRunTrace'
import { cn } from '@/lib/utils'
import { useTraceStore } from '@/stores/traceStore'

const GraphTab = lazy(() => import('@/features/trace/GraphTab').then((module) => ({ default: module.GraphTab })))

type TraceTab = 'timeline' | 'graph' | 'cost'

const TABS: readonly { id: TraceTab; label: string }[] = [
  { id: 'timeline', label: 'Timeline' },
  { id: 'graph', label: 'Graph' },
  { id: 'cost', label: 'Cost' },
]

const STATUS_DOT: Record<RunStatus, string> = {
  running: 'bg-amber live-blink',
  done: 'bg-green',
  error: 'bg-destructive',
  cancelled: 'bg-muted-foreground',
  incomplete: 'bg-amber',
}

const STATUS_LABEL: Record<RunStatus, string> = {
  running: 'running',
  done: 'finished',
  error: 'failed',
  cancelled: 'cancelled',
  incomplete: 'incomplete',
}

const NO_CITATIONS: never[] = []

function EmptyTrace() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 px-8 text-center text-xs text-muted-foreground">
      <Activity className="size-6 text-violet-soft" aria-hidden="true" />
      <p>Ask a question to watch the planner, agents and model calls here as they run, or press View trace on an earlier answer.</p>
    </div>
  )
}

function TabList({ tab, onChange, idPrefix }: { tab: TraceTab; onChange: (tab: TraceTab) => void; idPrefix: string }) {
  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = TABS.findIndex((item) => item.id === tab)
    const offset = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
    if (offset === 0) {
      return
    }
    const next = TABS[(index + offset + TABS.length) % TABS.length]
    if (next === undefined) {
      return
    }
    event.preventDefault()
    onChange(next.id)
    document.getElementById(`${idPrefix}-tab-${next.id}`)?.focus()
  }
  return (
    <div role="tablist" aria-label="Trace views" onKeyDown={handleKeyDown} className="flex gap-1 border-b border-trace-border px-3">
      {TABS.map((item) => {
        const selected = item.id === tab
        return (
          <button
            key={item.id}
            id={`${idPrefix}-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${idPrefix}-panel`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(item.id)}
            className={cn(
              '-mb-px border-b-2 px-2.5 py-2 text-xs tracking-wide transition-colors',
              selected ? 'border-violet-soft text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}

export function TracePanel({ onClose }: { onClose: () => void }) {
  const runId = useTraceStore((state) => state.activeRunId)
  const citations = useTraceStore((state) => (runId === null ? NO_CITATIONS : state.citations[runId] ?? NO_CITATIONS))
  const run = useRun(runId)
  const steps = useRunSteps(runId)
  const [tab, setTab] = useState<TraceTab>('timeline')
  const idPrefix = useId()
  const live = run?.live ?? false
  const status = deriveRunStatus(steps, live)

  return (
    <section aria-label="Reasoning trace" className="flex h-full min-h-0 flex-col bg-trace font-mono text-sm">
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-trace-border px-4">
        <h2 className="min-w-0 truncate text-xs font-semibold tracking-[0.18em] text-muted-foreground">
          TRACE{run !== undefined && <span className="text-foreground"> / RUN {shortRunId(run.runId)}</span>}
        </h2>
        {run !== undefined && (
          <>
            <span className="flex shrink-0 items-center gap-1.5 text-2xs whitespace-nowrap text-muted-foreground">
              <span className={cn('size-2 rounded-full', STATUS_DOT[status])} aria-hidden="true" />
              <span>{STATUS_LABEL[status]}</span>
            </span>
            <span className="text-2xs whitespace-nowrap text-foreground tabular-nums">{formatDuration(runDurationMs(steps))}</span>
            <span
              className={cn(
                'rounded border px-1.5 py-px text-3xs tracking-wider',
                live ? 'border-amber/50 text-amber' : 'border-trace-border text-muted-foreground',
              )}
            >
              {live ? 'LIVE' : 'HISTORY'}
            </span>
          </>
        )}
        <IconButton
          label="Close trace panel"
          shortcut={['Ctrl', '.']}
          icon={<PanelRightClose />}
          size="sm"
          onClick={onClose}
          className="ml-auto shrink-0"
        />
      </header>
      {run === undefined ? (
        <EmptyTrace />
      ) : (
        <>
          <TabList tab={tab} onChange={setTab} idPrefix={idPrefix} />
          <div
            id={`${idPrefix}-panel`}
            role="tabpanel"
            aria-labelledby={`${idPrefix}-tab-${tab}`}
            className="min-h-0 flex-1"
          >
            {tab === 'timeline' && <TimelineTab steps={steps} citations={citations} live={live} />}
            {tab === 'graph' && (
              <Suspense fallback={<SkeletonBlock className="h-full min-h-64 w-full" />}>
                <GraphTab steps={steps} runStatus={status} />
              </Suspense>
            )}
            {tab === 'cost' && <CostTab cost={costSummary(steps)} />}
          </div>
        </>
      )}
    </section>
  )
}
