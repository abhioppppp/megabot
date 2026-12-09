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
import type { DocumentItem } from '@/features/documents/documentsApi'

const LISTED_NAMES = 4

interface DeleteDocumentsDialogProps {
  documents: DocumentItem[]
  onCancel: () => void
  onConfirm: () => void
}

function describeTargets(documents: readonly DocumentItem[]): string {
  const [first] = documents
  if (documents.length === 1 && first !== undefined) {
    return `“${first.filename}” and its processed data will be permanently deleted.`
  }
  const names = documents.slice(0, LISTED_NAMES).map((document) => document.filename)
  const more = documents.length - names.length
  const listed = more > 0 ? `${names.join(', ')} and ${more} more` : names.join(', ')
  return `${listed} will be permanently deleted, with their tables and text index.`
}

export function DeleteDocumentsDialog({ documents, onCancel, onConfirm }: DeleteDocumentsDialogProps) {
  const count = documents.length
  return (
    <AlertDialog open={count > 0} onOpenChange={(open) => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{count === 1 ? 'Delete this document?' : `Delete ${count} documents?`}</AlertDialogTitle>
          <AlertDialogDescription>{describeTargets(documents)} This cannot be undone.</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" onClick={onConfirm}>
            {count === 1 ? 'Delete' : `Delete ${count}`}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
