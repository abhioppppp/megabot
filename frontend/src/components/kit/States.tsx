import { AlertTriangle, RotateCcw, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { Button } from '@/components/kit/Button'
import { cn } from '@/lib/utils'

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  description?: ReactNode
  action?: ReactNode
  className?: string
  compact?: boolean
}

export function EmptyState({ icon: Icon, title, description, action, className, compact = false }: EmptyStateProps) {
  return (
    <div className={cn('flex flex-col items-center justify-center gap-3 text-center', compact ? 'px-3 py-6' : 'px-6 py-12', className)}>
      <div className="grid size-11 place-items-center rounded-2xl border border-glass-border bg-glass text-violet-soft shadow-halo">
        <Icon className="size-5" aria-hidden="true" />
      </div>
      <div className="grid max-w-sm gap-1">
        <p className="font-heading text-sm font-semibold text-foreground">{title}</p>
        {description ? <div className="text-xs text-muted-foreground">{description}</div> : null}
      </div>
      {action}
    </div>
  )
}

interface ErrorStateProps {
  title?: string
  message: ReactNode
  onRetry?: () => void
  retryLabel?: string
  retrying?: boolean
  className?: string
  compact?: boolean
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
  retryLabel = 'Try again',
  retrying = false,
  className,
  compact = false,
}: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={cn(
        'flex flex-col gap-3 rounded-xl border border-destructive/30 bg-destructive/10 text-left',
        compact ? 'p-3' : 'p-4',
        className,
      )}
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
        <div className="grid gap-0.5">
          <p className="text-sm font-medium text-foreground">{title}</p>
          <div className="text-xs break-words text-foreground/80">{message}</div>
        </div>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" className="w-fit" onClick={onRetry} loading={retrying}>
          {retrying ? null : <RotateCcw aria-hidden="true" />}
          {retryLabel}
        </Button>
      ) : null}
    </div>
  )
}
