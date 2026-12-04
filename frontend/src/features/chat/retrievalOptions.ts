import { useShallow } from 'zustand/react/shallow'

import type { Citation, RetrievalOptions } from '@/features/chat/chatApi'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { useDocuments } from '@/features/documents/queries'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'

const SEARCHABLE_STORES: ReadonlySet<string> = new Set(['vector', 'both'])

export function isSearchable(document: DocumentItem): boolean {
  return document.status === 'ready' && SEARCHABLE_STORES.has(document.store)
}

export function useSearchableDocuments(): DocumentItem[] {
  const { data } = useDocuments()
  return (data ?? []).filter(isSearchable)
}

export function resolveRetrievalOptions(
  useDocuments: boolean,
  scopedDocumentIds: string[],
  available: DocumentItem[],
): RetrievalOptions {
  if (!useDocuments) {
    return { retrieval: 'none', documentIds: null }
  }
  const availableIds = new Set(available.map((document) => document.id))
  const scoped = scopedDocumentIds.filter((id) => availableIds.has(id))
  return { retrieval: 'rag', documentIds: scoped.length > 0 ? scoped : null }
}

export function useRetrievalOptions(): () => RetrievalOptions {
  const available = useSearchableDocuments()
  const { useDocuments, scopedDocumentIds } = useChatOptionsStore(
    useShallow((state) => ({ useDocuments: state.useDocuments, scopedDocumentIds: state.scopedDocumentIds })),
  )
  return () => resolveRetrievalOptions(useDocuments, scopedDocumentIds, available)
}

export function sourceLabel(citation: Pick<Citation, 'filename' | 'page'>): string {
  return citation.page === null ? citation.filename : `${citation.filename}, page ${citation.page}`
}
