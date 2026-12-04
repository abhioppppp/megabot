import { AlertCircle, CheckCircle2, Clock, Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { cn } from '@/lib/utils'

function Chip({ className, children }: { className: string; children: ReactNode }) {
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium', className)}>
      {children}
    </span>
  )
}

function stepLabel(step: string | null): string {
  return step === null ? 'processing' : `processing · ${step.replaceAll('_', ' ')}`
}

function FailedChip({ error }: { error: string | null }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<span className="cursor-help" />}>
        <Chip className="bg-destructive/10 text-destructive">
          <AlertCircle className="size-3" />
          failed
        </Chip>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm whitespace-normal">{error ?? 'Unknown error'}</TooltipContent>
    </Tooltip>
  )
}

export function StatusChip({ document }: { document: DocumentItem }) {
  switch (document.status) {
    case 'ready':
      return (
        <Chip className="bg-emerald-500/10 text-emerald-700">
          <CheckCircle2 className="size-3" />
          ready
        </Chip>
      )
    case 'processing':
      return (
        <Chip className="bg-sky-500/10 text-sky-700">
          <Loader2 className="size-3 animate-spin" />
          {stepLabel(document.step)}
        </Chip>
      )
    case 'failed':
      return <FailedChip error={document.error} />
    default:
      return (
        <Chip className="bg-muted text-muted-foreground">
          <Clock className="size-3" />
          queued
        </Chip>
      )
  }
}
