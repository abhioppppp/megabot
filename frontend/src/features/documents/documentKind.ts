import type { DocumentItem } from '@/features/documents/documentsApi'

export type DocumentKind = 'prose' | 'table' | 'hybrid'

export function documentKind(document: Pick<DocumentItem, 'store' | 'detected_type'>): DocumentKind | null {
  switch (document.store) {
    case 'vector':
      return 'prose'
    case 'sql':
      return 'table'
    case 'both':
      return 'hybrid'
    case 'none':
      break
  }
  switch (document.detected_type) {
    case 'unstructured':
      return 'prose'
    case 'structured':
      return 'table'
    case 'hybrid':
      return 'hybrid'
    case 'unknown':
      return null
  }
}
