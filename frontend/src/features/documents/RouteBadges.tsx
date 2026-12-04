import { Database, FileText, Layers, Pin } from 'lucide-react'
import type { ReactNode } from 'react'

import type { DetectedType, DocumentItem, DocumentStore } from '@/features/documents/documentsApi'
import { formatConfidence } from '@/features/documents/format'
import { cn } from '@/lib/utils'

const TYPE_STYLES: Record<Exclude<DetectedType, 'unknown'>, string> = {
  structured: 'bg-route-data/15 text-route-data',
  unstructured: 'bg-route-documents/15 text-route-documents',
  hybrid: 'bg-violet/15 text-violet-soft',
}

const STORE_LABELS: Record<Exclude<DocumentStore, 'none'>, string> = {
  sql: 'SQL',
  vector: 'Vector',
  both: 'SQL + Vector',
}

const STORE_ICONS: Record<Exclude<DocumentStore, 'none'>, ReactNode> = {
  sql: <Database className="size-3" />,
  vector: <FileText className="size-3" />,
  both: <Layers className="size-3" />,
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

export function StoreBadge({ store }: { store: DocumentStore }) {
  if (store === 'none') {
    return null
  }
  return (
    <Pill className="bg-muted text-foreground">
      {STORE_ICONS[store]}
      {STORE_LABELS[store]}
    </Pill>
  )
}
