import { FileText } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { DocumentDrawer } from '@/features/documents/DocumentDrawer'
import type { DocumentItem, RouteOverrideChoice, UploadResult } from '@/features/documents/documentsApi'
import { DocumentsTable } from '@/features/documents/DocumentsTable'
import { DropZone } from '@/features/documents/DropZone'
import {
  useDeleteDocument,
  useDocuments,
  useReindexDocument,
  useUploadDocuments,
} from '@/features/documents/queries'

function announceUploadResults(results: UploadResult[]) {
  const created = results.filter((result) => result.outcome === 'created')
  if (created.length > 0) {
    toast.success(created.length === 1 ? `Uploaded ${created[0]?.filename}` : `Uploaded ${created.length} files`)
  }
  for (const result of results) {
    if (result.outcome === 'duplicate') {
      const version = result.document === null ? '' : ` (v${result.document.version})`
      const existingName = result.document?.filename ?? result.filename
      toast.info(`${result.filename} is a duplicate`, {
        description: `The same content is already uploaded as ${existingName}${version}.`,
      })
    } else if (result.outcome === 'rejected') {
      toast.error(`${result.filename} was rejected`, { description: result.error ?? undefined })
    }
  }
}

function EmptyDocuments() {
  return (
    <div className="flex flex-col items-center gap-2 py-12 text-center text-sm text-muted-foreground">
      <FileText className="size-6" />
      <p>No documents yet. Upload a file to get started.</p>
    </div>
  )
}

interface DeleteDocumentDialogProps {
  document: DocumentItem | null
  isDeleting: boolean
  onCancel: () => void
  onConfirm: () => void
}

function DeleteDocumentDialog({ document, isDeleting, onCancel, onConfirm }: DeleteDocumentDialogProps) {
  return (
    <AlertDialog open={document !== null} onOpenChange={(open) => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this document?</AlertDialogTitle>
          <AlertDialogDescription>
            “{document?.filename}” (v{document?.version}) and its processed data will be permanently deleted.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={isDeleting}>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" disabled={isDeleting} onClick={onConfirm}>
            {isDeleting ? 'Deleting…' : 'Delete'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function DocumentsList() {
  const { data: documents, isPending, isError, error } = useDocuments()
  const deleteMutation = useDeleteDocument()
  const reindexMutation = useReindexDocument()
  const [pendingDelete, setPendingDelete] = useState<DocumentItem | null>(null)
  const [detailsId, setDetailsId] = useState<string | null>(null)

  function confirmDelete() {
    if (pendingDelete === null) {
      return
    }
    const target = pendingDelete
    deleteMutation.mutate(target.id, {
      onSuccess: () => {
        setPendingDelete(null)
        toast.success(`Deleted ${target.filename}`)
      },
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

  if (isPending) {
    return <p className="text-sm text-muted-foreground">Loading documents…</p>
  }
  if (isError) {
    return <p className="text-sm text-destructive">Could not load documents: {error.message}</p>
  }
  if (documents.length === 0) {
    return <EmptyDocuments />
  }
  return (
    <>
      <DocumentsTable
        documents={documents}
        pendingReindexId={reindexMutation.isPending ? (reindexMutation.variables?.documentId ?? null) : null}
        onDelete={setPendingDelete}
        onReindex={(document) => reindex(document)}
        onOpenDetails={(document) => setDetailsId(document.id)}
      />
      <DocumentDrawer
        documentId={detailsId}
        isReindexing={reindexMutation.isPending && reindexMutation.variables?.documentId === detailsId}
        onClose={() => setDetailsId(null)}
        onReindex={reindex}
      />
      <DeleteDocumentDialog
        document={pendingDelete}
        isDeleting={deleteMutation.isPending}
        onCancel={() => setPendingDelete(null)}
        onConfirm={confirmDelete}
      />
    </>
  )
}

export function DocumentsPage() {
  const uploadMutation = useUploadDocuments()

  function upload(files: File[]) {
    uploadMutation.mutate(files, {
      onSuccess: announceUploadResults,
      onError: (uploadError) => toast.error('Upload failed', { description: uploadError.message }),
    })
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid w-full max-w-5xl gap-6 px-6 py-8">
        <div>
          <h1 className="text-xl font-semibold">Documents</h1>
          <p className="text-sm text-muted-foreground">
            Each uploaded file is parsed in the background, then routed to SQL tables, the text index, or both. Open
            a file to see why.
          </p>
        </div>
        <DropZone isUploading={uploadMutation.isPending} onFiles={upload} />
        <DocumentsList />
      </div>
    </div>
  )
}
