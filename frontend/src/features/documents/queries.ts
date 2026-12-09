import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import {
  deleteDocument,
  getChunkPreview,
  getDocumentDetails,
  listDocuments,
  reindexDocument,
  type DocumentItem,
  type ReindexRequest,
} from '@/features/documents/documentsApi'

export const DOCUMENTS_KEY = ['documents'] as const
const DETAILS_KEY = 'document-details'
const CHUNKS_KEY = 'document-chunks'
const ACTIVE_POLL_INTERVAL_MS = 2000
export const PREVIEW_CHUNK_LIMIT = 5

export function isInProgress(document: Pick<DocumentItem, 'status'>): boolean {
  return document.status === 'queued' || document.status === 'processing' || document.status === 'uploaded'
}

export function useDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: listDocuments,
    refetchInterval: (query) => ((query.state.data ?? []).some(isInProgress) ? ACTIVE_POLL_INTERVAL_MS : false),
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

export function useChunkPreview(documentId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: [CHUNKS_KEY, documentId],
    queryFn: () => getChunkPreview(documentId ?? '', PREVIEW_CHUNK_LIMIT),
    enabled: documentId !== null && enabled,
  })
}

export async function invalidateDocuments(queryClient: QueryClient): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY }),
    queryClient.invalidateQueries({ queryKey: [DETAILS_KEY] }),
    queryClient.invalidateQueries({ queryKey: [CHUNKS_KEY] }),
  ])
}

export function rememberUploadedDocument(queryClient: QueryClient, document: DocumentItem): void {
  queryClient.setQueryData<DocumentItem[]>(DOCUMENTS_KEY, (documents) => {
    if (documents === undefined || documents.some((item) => item.id === document.id)) {
      return documents
    }
    return [document, ...documents]
  })
}

export interface DeleteFailure {
  document: DocumentItem
  message: string
}

export interface DeleteOutcome {
  deleted: DocumentItem[]
  failed: DeleteFailure[]
}

interface DocumentsSnapshot {
  previous: DocumentItem[] | undefined
}

export async function deleteMany(documents: readonly DocumentItem[]): Promise<DeleteOutcome> {
  const settled = await Promise.allSettled(documents.map((document) => deleteDocument(document.id)))
  const outcome: DeleteOutcome = { deleted: [], failed: [] }
  settled.forEach((result, index) => {
    const document = documents[index]
    if (document === undefined) {
      return
    }
    if (result.status === 'fulfilled') {
      outcome.deleted.push(document)
    } else {
      const message = result.reason instanceof Error ? result.reason.message : 'Delete failed'
      outcome.failed.push({ document, message })
    }
  })
  return outcome
}

export function restoreFailed(
  current: readonly DocumentItem[] | undefined,
  previous: readonly DocumentItem[] | undefined,
  failedIds: ReadonlySet<string>,
): DocumentItem[] | undefined {
  if (previous === undefined) {
    return current === undefined ? undefined : [...current]
  }
  const present = new Set((current ?? []).map((document) => document.id))
  const kept = new Set([...present, ...failedIds])
  return previous.filter((document) => kept.has(document.id))
}

export function useDeleteDocuments() {
  const queryClient = useQueryClient()
  return useMutation<DeleteOutcome, Error, DocumentItem[], DocumentsSnapshot>({
    mutationFn: deleteMany,
    onMutate: async (documents) => {
      await queryClient.cancelQueries({ queryKey: DOCUMENTS_KEY })
      const previous = queryClient.getQueryData<DocumentItem[]>(DOCUMENTS_KEY)
      const removing = new Set(documents.map((document) => document.id))
      queryClient.setQueryData<DocumentItem[]>(DOCUMENTS_KEY, (current) =>
        current?.filter((document) => !removing.has(document.id)),
      )
      return { previous }
    },
    onSuccess: (outcome, _documents, context) => {
      if (outcome.failed.length === 0) {
        return
      }
      const failedIds = new Set(outcome.failed.map((failure) => failure.document.id))
      queryClient.setQueryData<DocumentItem[]>(DOCUMENTS_KEY, (current) =>
        restoreFailed(current, context?.previous, failedIds),
      )
    },
    onError: (_error, _documents, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(DOCUMENTS_KEY, context.previous)
      }
    },
    onSettled: () => invalidateDocuments(queryClient),
  })
}

function markQueued(documents: DocumentItem[] | undefined, documentId: string): DocumentItem[] | undefined {
  return documents?.map((document) =>
    document.id === documentId ? { ...document, status: 'queued', step: null, error: null } : document,
  )
}

export function useReindexDocument() {
  const queryClient = useQueryClient()
  return useMutation<DocumentItem, Error, ReindexRequest, DocumentsSnapshot>({
    mutationFn: reindexDocument,
    onMutate: async ({ documentId }) => {
      await queryClient.cancelQueries({ queryKey: DOCUMENTS_KEY })
      const previous = queryClient.getQueryData<DocumentItem[]>(DOCUMENTS_KEY)
      queryClient.setQueryData<DocumentItem[]>(DOCUMENTS_KEY, (current) => markQueued(current, documentId))
      return { previous }
    },
    onError: (_error, _request, context) => {
      if (context?.previous !== undefined) {
        queryClient.setQueryData(DOCUMENTS_KEY, context.previous)
      }
    },
    onSettled: () => invalidateDocuments(queryClient),
  })
}
