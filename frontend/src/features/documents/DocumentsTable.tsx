import { PanelRightOpen, RefreshCw, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { isInProgress } from '@/features/documents/queries'
import { StoreBadge, TypeBadge } from '@/features/documents/RouteBadges'
import { StatusChip } from '@/features/documents/StatusChip'

const UPLOADED_AT_FORMAT = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const SIZE_UNITS: readonly string[] = ['B', 'KB', 'MB', 'GB']
const BYTES_PER_UNIT = 1024

function formatSize(bytes: number): string {
  let value = bytes
  let unitIndex = 0
  while (value >= BYTES_PER_UNIT && unitIndex < SIZE_UNITS.length - 1) {
    value /= BYTES_PER_UNIT
    unitIndex += 1
  }
  const digits = unitIndex === 0 || value >= 10 ? 0 : 1
  return `${value.toFixed(digits)} ${SIZE_UNITS[unitIndex]}`
}

interface DocumentsTableProps {
  documents: DocumentItem[]
  pendingReindexId: string | null
  onDelete: (document: DocumentItem) => void
  onReindex: (document: DocumentItem) => void
  onOpenDetails: (document: DocumentItem) => void
}

const HEADERS: readonly string[] = ['File', 'Version', 'Size', 'Status', 'Type', 'Store', 'Uploaded', '']

function DocumentRow({
  document,
  pendingReindexId,
  onDelete,
  onReindex,
  onOpenDetails,
}: DocumentsTableProps & { document: DocumentItem }) {
  const busy = isInProgress(document)
  return (
    <tr className="border-b border-border last:border-0">
      <td className="max-w-72 px-3 py-2 font-medium">
        <button
          type="button"
          className="max-w-full truncate text-left hover:underline"
          title={document.filename}
          onClick={() => onOpenDetails(document)}
        >
          {document.filename}
        </button>
      </td>
      <td className="px-3 py-2 tabular-nums">v{document.version}</td>
      <td className="px-3 py-2 tabular-nums text-muted-foreground">{formatSize(document.size_bytes)}</td>
      <td className="px-3 py-2">
        <StatusChip document={document} />
      </td>
      <td className="px-3 py-2">
        <TypeBadge document={document} />
      </td>
      <td className="px-3 py-2">
        <StoreBadge store={document.store} />
      </td>
      <td className="px-3 py-2 whitespace-nowrap text-muted-foreground">
        {UPLOADED_AT_FORMAT.format(new Date(document.created_at))}
      </td>
      <td className="px-3 py-2">
        <div className="flex justify-end gap-1">
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => onOpenDetails(document)}
            aria-label={`Details for ${document.filename}`}
            title="Details"
          >
            <PanelRightOpen />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            disabled={busy || pendingReindexId === document.id}
            onClick={() => onReindex(document)}
            aria-label={`Reindex ${document.filename}`}
            title="Reindex"
          >
            <RefreshCw />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            disabled={document.status === 'processing'}
            onClick={() => onDelete(document)}
            aria-label={`Delete ${document.filename}`}
            title="Delete"
          >
            <Trash2 />
          </Button>
        </div>
      </td>
    </tr>
  )
}

export function DocumentsTable(props: DocumentsTableProps) {
  return (
    <div className="overflow-x-auto rounded-xl border border-border">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
          <tr>
            {HEADERS.map((header, index) => (
              <th key={header || `column-${index}`} className="px-3 py-2 font-medium">
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.documents.map((document) => (
            <DocumentRow key={document.id} {...props} document={document} />
          ))}
        </tbody>
      </table>
    </div>
  )
}
