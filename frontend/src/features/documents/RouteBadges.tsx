import { Pin } from 'lucide-react'
import type { ReactNode } from 'react'

import type { DetectedType, DocumentItem } from '@/features/documents/documentsApi'
import { formatConfidence } from '@/features/documents/format'
import { cn } from '@/lib/utils'

const TYPE_STYLES: Record<Exclude<DetectedType, 'unknown'>, string> = {
  structured: 'bg-route-data/15 text-route-data',
  unstructured: 'bg-route-documents/15 text-route-documents',
  hybrid: 'bg-violet/15 text-violet-soft',
}

function Pill({ className, children, title }: { className: string; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap', className)}
    >
      {children}
    </span>
  )
}

export function TypeBadge({ document }: { document: DocumentItem }) {
  if (document.detected_type === 'unknown') {
    return null
  }
  const confidence = formatConfidence(document.router_confidence)
  const overridden = document.route_override !== null
  return (
    <Pill
      className={TYPE_STYLES[document.detected_type]}
      title={overridden ? 'Set manually' : `Router confidence ${confidence}`}
    >
      {overridden && <Pin className="size-3" />}
      {document.detected_type}
      {!overridden && confidence !== '' && <span className="opacity-70 tabular-nums">{confidence}</span>}
    </Pill>
  )
}
