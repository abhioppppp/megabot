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

export function documentsButtonDescription(summary: SidebarDocumentsSummary): string {
  const files = summary.total === 1 ? '1 file' : `${summary.total} files`
  return summary.inProgress > 0 ? `${files}, ${summary.inProgress} processing` : files
}
