import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  deleteDocument,
  getDocumentDetails,
  listDocuments,
  reindexDocument,
  uploadDocuments,
  type DocumentItem,
} from '@/features/documents/documentsApi'

const DOCUMENTS_KEY = ['documents'] as const
const DETAILS_KEY = 'document-details'
const ACTIVE_POLL_INTERVAL_MS = 2000

export function isInProgress(document: DocumentItem): boolean {
  return document.status === 'queued' || document.status === 'processing'
}

export function useDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: listDocuments,
    refetchInterval: (query) =>
      (query.state.data ?? []).some(isInProgress) ? ACTIVE_POLL_INTERVAL_MS : false,
  })
}

export function useDocumentDetails(documentId: string | null) {
  return useQuery({
    queryKey: [DETAILS_KEY, documentId],
    queryFn: () => getDocumentDetails(documentId ?? ''),
    enabled: documentId !== null,
    refetchInterval: (query) =>
      query.state.data !== undefined && isInProgress(query.state.data.document) ? ACTIVE_POLL_INTERVAL_MS : false,
  })
}

function useInvalidateDocuments() {
  const queryClient = useQueryClient()
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
      queryClient.invalidateQueries({ queryKey: [DETAILS_KEY] }),
    ])
  }
}

export function useUploadDocuments() {
  const invalidate = useInvalidateDocuments()
  return useMutation({ mutationFn: uploadDocuments, onSettled: invalidate })
}

export function useDeleteDocument() {
  const invalidate = useInvalidateDocuments()
  return useMutation({ mutationFn: deleteDocument, onSettled: invalidate })
}

export function useReindexDocument() {
  const invalidate = useInvalidateDocuments()
  return useMutation({ mutationFn: reindexDocument, onSettled: invalidate })
}
