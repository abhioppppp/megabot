import { Check, CircleDashed, Loader2, Minus, X, type LucideIcon } from 'lucide-react'

import type { PipelineStage, PipelineStageState } from '@/features/documents/pipeline'
import { cn } from '@/lib/utils'

const STATE_ICON: Record<PipelineStageState, LucideIcon> = {
  pending: CircleDashed,
  active: Loader2,
  done: Check,
  failed: X,
  skipped: Minus,
}

const STATE_LABEL: Record<PipelineStageState, string> = {
  pending: 'waiting',
  active: 'running',
  done: 'done',
  failed: 'failed',
  skipped: 'skipped',
}

const DOT_STYLE: Record<PipelineStageState, string> = {
  pending: 'border-border text-muted-foreground/70',
  active: 'border-primary/60 bg-primary/15 text-primary',
  done: 'border-green/50 bg-green/15 text-green',
  failed: 'border-destructive/60 bg-destructive/15 text-destructive',
  skipped: 'border-border bg-muted/40 text-muted-foreground',
}

const LINE_STYLE: Record<PipelineStageState, string> = {
  pending: 'bg-border',
  active: 'bg-primary/40',
  done: 'bg-green/40',
  failed: 'bg-destructive/40',
  skipped: 'bg-border',
}

interface PipelineStepsProps {
  stages: readonly PipelineStage[]
  compact?: boolean
  className?: string
}

function StageDot({ stage, compact }: { stage: PipelineStage; compact: boolean }) {
  const Icon = STATE_ICON[stage.state]
  return (
    <span
      className={cn(
        'grid shrink-0 place-items-center rounded-full border transition-colors motion-base',
        compact ? 'size-4' : 'size-6',
        DOT_STYLE[stage.state],
      )}
    >
      <Icon className={cn(compact ? 'size-2.5' : 'size-3.5', stage.state === 'active' && 'animate-spin')} aria-hidden="true" />
    </span>
  )
}

export function PipelineSteps({ stages, compact = false, className }: PipelineStepsProps) {
  return (
    <ol aria-label="Processing steps" className={cn('flex w-full items-start', className)}>
      {stages.map((stage, index) => (
        <li
          key={stage.id}
          className={cn('flex min-w-0 items-start', index < stages.length - 1 && 'flex-1')}
          aria-current={stage.state === 'active' ? 'step' : undefined}
        >
          <div className={cn('grid min-w-0 justify-items-center gap-1', compact ? 'w-4' : 'w-16')}>
            <StageDot stage={stage} compact={compact} />
            <span className={cn(compact ? 'sr-only' : 'text-center text-2xs leading-tight text-muted-foreground')}>
              {stage.label}
              <span className="sr-only">: {STATE_LABEL[stage.state]}</span>
            </span>
          </div>
          {index < stages.length - 1 && (
            <span
              aria-hidden="true"
              className={cn('h-px min-w-2 flex-1', compact ? 'mt-2' : 'mt-3', LINE_STYLE[stage.state])}
            />
          )}
        </li>
      ))}
    </ol>
  )
}
