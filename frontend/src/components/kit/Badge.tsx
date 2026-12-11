import { AlertCircle, CheckCircle2, CircleDashed, Info, Loader2, TriangleAlert, type LucideIcon } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'

import { ROUTE_TONE_STYLES, type RouteTone } from '@/components/kit/styles'
import { cn } from '@/lib/utils'

const BADGE_BASE = 'inline-flex w-fit shrink-0 items-center gap-1 rounded-md border px-1.5 py-0.5 text-2xs font-medium whitespace-nowrap [&>svg]:size-3 [&>svg]:shrink-0'

interface RouteBadgeProps extends ComponentProps<'span'> {
  tone: RouteTone
  icon?: ReactNode
}

export function RouteBadge({ tone, icon, className, children, ...props }: RouteBadgeProps) {
  return (
    <span data-tone={tone} className={cn(BADGE_BASE, ROUTE_TONE_STYLES[tone], className)} {...props}>
      {icon}
      {children}
    </span>
  )
}

export type StatusTone = 'success' | 'running' | 'pending' | 'warning' | 'error' | 'info' | 'neutral'

const STATUS_STYLES: Record<StatusTone, string> = {
  success: 'border-green/40 bg-green/10 text-green',
  running: 'border-primary/40 bg-primary/10 text-primary',
  pending: 'border-border bg-muted/40 text-muted-foreground',
  warning: 'border-warning/40 bg-warning/10 text-warning',
  error: 'border-destructive/40 bg-destructive/10 text-destructive',
  info: 'border-border bg-muted text-muted-foreground',
  neutral: 'border-border bg-muted/40 text-muted-foreground',
}

const STATUS_ICONS: Record<StatusTone, LucideIcon> = {
  success: CheckCircle2,
  running: Loader2,
  pending: CircleDashed,
  warning: TriangleAlert,
  error: AlertCircle,
  info: Info,
  neutral: CircleDashed,
}

interface StatusBadgeProps extends ComponentProps<'span'> {
  tone: StatusTone
  showIcon?: boolean
}

export function StatusBadge({ tone, showIcon = true, className, children, ...props }: StatusBadgeProps) {
  const Icon = STATUS_ICONS[tone]
  return (
    <span data-tone={tone} className={cn(BADGE_BASE, STATUS_STYLES[tone], className)} {...props}>
      {showIcon ? <Icon className={tone === 'running' ? 'animate-spin' : undefined} aria-hidden="true" /> : null}
      {children}
    </span>
  )
}
