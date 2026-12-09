import type { DocumentItem, DocumentStatus } from '@/features/documents/documentsApi'

const IN_PROGRESS_STATUSES: ReadonlySet<DocumentStatus> = new Set(['uploaded', 'queued', 'processing'])

export interface SidebarDocumentsSummary {
  total: number
  inProgress: number
}

export function summarizeDocuments(documents: readonly Pick<DocumentItem, 'status'>[]): SidebarDocumentsSummary {
  return {
    total: documents.length,
    inProgress: documents.filter((document) => IN_PROGRESS_STATUSES.has(document.status)).length,
  }
}

export function documentsButtonLabel(summary: SidebarDocumentsSummary | null): string {
  if (summary === null) {
    return 'Documents'
  }
  const files = summary.total === 1 ? '1 file' : `${summary.total} files`
  const progress = summary.inProgress > 0 ? `, ${summary.inProgress} processing` : ''
  return `Documents, ${files}${progress}`
}
