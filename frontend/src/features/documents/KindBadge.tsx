import { Database, FileText, Layers } from 'lucide-react'
import type { ReactNode } from 'react'

import { RouteBadge } from '@/components/kit/Badge'
import type { RouteTone } from '@/components/kit/styles'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { documentKind, type DocumentKind } from '@/features/documents/documentKind'

const KIND_TONE: Record<DocumentKind, RouteTone> = { prose: 'documents', table: 'data', hybrid: 'hybrid' }

const KIND_ICON: Record<DocumentKind, ReactNode> = {
  prose: <FileText aria-hidden="true" />,
  table: <Database aria-hidden="true" />,
  hybrid: <Layers aria-hidden="true" />,
}

const KIND_TITLE: Record<DocumentKind, string> = {
  prose: 'Text, searched in the vector index',
  table: 'Tables, queried with SQL',
  hybrid: 'Text and tables, in both stores',
}

interface KindBadgeProps {
  document: Pick<DocumentItem, 'store' | 'detected_type'>
  showIcon?: boolean
}

export function KindBadge({ document, showIcon = true }: KindBadgeProps) {
  const kind = documentKind(document)
  if (kind === null) {
    return <span className="text-xs text-muted-foreground">—</span>
  }
  return (
    <RouteBadge tone={KIND_TONE[kind]} icon={showIcon ? KIND_ICON[kind] : undefined} title={KIND_TITLE[kind]}>
      {kind}
    </RouteBadge>
  )
}
