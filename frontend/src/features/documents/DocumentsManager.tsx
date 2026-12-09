import { useDebouncedValue } from '@mantine/hooks'
import { FileStack, SearchX } from 'lucide-react'
import { useMemo, useState } from 'react'
import { toast } from 'sonner'

import { Button } from '@/components/kit/Button'
import { LoadingRegion, SkeletonTable } from '@/components/kit/Skeleton'
import { EmptyState, ErrorState } from '@/components/kit/States'
import { DeleteDocumentsDialog } from '@/features/documents/DeleteDocumentsDialog'
import { DocumentDrawer } from '@/features/documents/DocumentDrawer'
import type { DocumentItem, RouteOverrideChoice } from '@/features/documents/documentsApi'
import { DocumentsTable } from '@/features/documents/DocumentsTable'
import {
  DEFAULT_FILTERS,
  DEFAULT_SORT,
  filterDocuments,
  hasActiveFilters,
  isDeletable,
  nextSort,
  sortDocuments,
  type DocumentFilters,
  type DocumentSort,
  type SortKey,
} from '@/features/documents/documentsTableModel'
import { BulkBar, DocumentsToolbar } from '@/features/documents/DocumentsToolbar'
import { DropZone } from '@/features/documents/DropZone'
import { useDeleteDocuments, useDocuments, useReindexDocument, type DeleteOutcome } from '@/features/documents/queries'
import { UploadList } from '@/features/documents/UploadList'
import { useDocumentUploads } from '@/features/documents/useDocumentUploads'

const SEARCH_DEBOUNCE_MS = 200

function announceDeletes(outcome: DeleteOutcome) {
  const deleted = outcome.deleted.length
  if (deleted > 0) {
    toast.success(deleted === 1 ? `Deleted ${outcome.deleted[0]?.filename}` : `Deleted ${deleted} documents`)
  }
  for (const failure of outcome.failed) {
    toast.error(`Could not delete ${failure.document.filename}`, { description: failure.message })
  }
}

function useSelection(documents: readonly DocumentItem[]) {
  const [selectedIds, setSelectedIds] = useState<ReadonlySet<string>>(new Set())
  const deletableIds = useMemo(
    () => new Set(documents.filter(isDeletable).map((document) => document.id)),
    [documents],
  )
  const effective = useMemo(
    () => new Set([...selectedIds].filter((id) => deletableIds.has(id))),
    [selectedIds, deletableIds],
  )

  function toggle(document: DocumentItem, selected: boolean) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (selected) {
        next.add(document.id)
      } else {
        next.delete(document.id)
      }
      return next
    })
  }

  function toggleShown(shown: readonly DocumentItem[], selected: boolean) {
    setSelectedIds((current) => {
      const next = new Set(current)
      for (const document of shown.filter(isDeletable)) {
        if (selected) {
          next.add(document.id)
        } else {
          next.delete(document.id)
        }
      }
      return next
    })
  }

  return { selectedIds: effective, toggle, toggleShown, clear: () => setSelectedIds(new Set()) }
}

interface DocumentsManagerProps {
  detailsId: string | null
  onDetailsChange: (documentId: string | null) => void
  compact?: boolean
}

export function DocumentsManager({ detailsId, onDetailsChange, compact = false }: DocumentsManagerProps) {
  const { data: documents, isPending, isError, error, refetch, isRefetching } = useDocuments()
  const { upload, isUploading } = useDocumentUploads()
  const deleteMutation = useDeleteDocuments()
  const reindexMutation = useReindexDocument()
  const [query, setQuery] = useState('')
  const [debouncedQuery] = useDebouncedValue(query, SEARCH_DEBOUNCE_MS)
  const [filters, setFilters] = useState<DocumentFilters>(DEFAULT_FILTERS)
  const [sort, setSort] = useState<DocumentSort>(DEFAULT_SORT)
  const [pendingDelete, setPendingDelete] = useState<DocumentItem[]>([])
  const allDocuments = useMemo(() => documents ?? [], [documents])
  const selection = useSelection(allDocuments)

  const activeFilters = { ...filters, query: debouncedQuery }
  const shown = sortDocuments(filterDocuments(allDocuments, activeFilters), sort)

  function confirmDelete() {
    const targets = pendingDelete
    setPendingDelete([])
    selection.clear()
    deleteMutation.mutate(targets, {
      onSuccess: announceDeletes,
      onError: (deleteError) => toast.error('Delete failed', { description: deleteError.message }),
    })
  }

  function reindex(document: DocumentItem, routeOverride?: RouteOverrideChoice) {
    reindexMutation.mutate(
      { documentId: document.id, routeOverride },
      {
        onSuccess: () => toast.success(`Reindexing ${document.filename}`),
        onError: (reindexError) => toast.error('Reindex failed', { description: reindexError.message }),
      },
    )
  }

  function clearFilters() {
    setQuery('')
    setFilters(DEFAULT_FILTERS)
  }

  function renderList() {
    if (isPending) {
      return (
        <LoadingRegion label="Loading documents">
          <SkeletonTable rows={4} columns={compact ? 4 : 6} />
        </LoadingRegion>
      )
    }
    if (isError) {
      return (
        <ErrorState
          title="Could not load documents"
          message={error.message}
          onRetry={() => void refetch()}
          retrying={isRefetching}
        />
      )
    }
    if (allDocuments.length === 0) {
      return (
        <EmptyState
          icon={FileStack}
          title="No documents yet"
          description="Upload a PDF, Word file, slide deck or spreadsheet. Tables go to SQL, text goes to the search index."
        />
      )
    }
    return (
      <div className="grid gap-3">
        <DocumentsToolbar query={query} filters={filters} onQueryChange={setQuery} onFiltersChange={setFilters} />
        {selection.selectedIds.size > 0 && (
          <BulkBar
            count={selection.selectedIds.size}
            onClear={selection.clear}
            onDelete={() => setPendingDelete(allDocuments.filter((document) => selection.selectedIds.has(document.id)))}
          />
        )}
        {shown.length === 0 ? (
          <EmptyState
            icon={SearchX}
            title="No documents match"
            compact
            description={hasActiveFilters(activeFilters) ? 'Try another search or clear the filters.' : undefined}
            action={
              <Button variant="outline" size="sm" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <DocumentsTable
            documents={shown}
            sort={sort}
            selectedIds={selection.selectedIds}
            pendingReindexId={reindexMutation.isPending ? (reindexMutation.variables?.documentId ?? null) : null}
            onSort={(key: SortKey) => setSort((current) => nextSort(current, key))}
            onToggle={selection.toggle}
            onToggleAll={(selected) => selection.toggleShown(shown, selected)}
            onDelete={(document) => setPendingDelete([document])}
            onReindex={(document) => reindex(document)}
            onOpenDetails={(document) => onDetailsChange(document.id)}
          />
        )}
        <p className="text-xs text-muted-foreground" aria-live="polite">
          Showing {shown.length} of {allDocuments.length}
        </p>
      </div>
    )
  }

  return (
    <div className="grid gap-5">
      <DropZone isUploading={isUploading} onFiles={upload} compact={compact} />
      <UploadList onOpenDetails={onDetailsChange} />
      {renderList()}
      <DocumentDrawer
        documentId={detailsId}
        isReindexing={reindexMutation.isPending && reindexMutation.variables?.documentId === detailsId}
        onClose={() => onDetailsChange(null)}
        onReindex={reindex}
      />
      <DeleteDocumentsDialog documents={pendingDelete} onCancel={() => setPendingDelete([])} onConfirm={confirmDelete} />
    </div>
  )
}
