import { FileText, Settings2 } from 'lucide-react'
import { Link } from 'react-router'

import { LoadingRegion, SkeletonList } from '@/components/kit/Skeleton'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { documentKind } from '@/features/documents/documentKind'
import { KindBadge } from '@/features/documents/KindBadge'
import { useDocuments } from '@/features/documents/queries'
import { cn } from '@/lib/utils'
import { useLayoutStore } from '@/stores/layoutStore'

function DocumentRow({ document, onNavigate }: { document: DocumentItem; onNavigate?: () => void }) {
  const kind = documentKind(document)
  const ready = document.status === 'ready'
  return (
    <li>
      <Link
        to={`/documents?doc=${encodeURIComponent(document.id)}`}
        onClick={onNavigate}
        title={document.filename}
        className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm transition-colors motion-fast hover:bg-sidebar-accent"
      >
        <FileText className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className={cn('min-w-0 flex-1 truncate', !ready && 'text-muted-foreground')}>{document.filename}</span>
        {ready ? (
          kind !== null && <KindBadge document={document} showIcon={false} />
        ) : (
          <span className="text-2xs text-muted-foreground">{document.status}</span>
        )}
      </Link>
    </li>
  )
}

function DocumentRows({ onNavigate }: { onNavigate?: () => void }) {
  const { data: documents, isPending, isError } = useDocuments()
  if (isPending) {
    return (
      <LoadingRegion label="Loading documents">
        <SkeletonList rows={2} />
      </LoadingRegion>
    )
  }
  if (isError) {
    return <p className="px-2 py-1 text-xs text-destructive">Could not load documents.</p>
  }
  if (documents.length === 0) {
    return <p className="px-2 py-1 text-xs text-muted-foreground">No documents yet.</p>
  }
  return (
    <ul className="flex flex-col gap-0.5">
      {documents.map((document) => (
        <DocumentRow key={document.id} document={document} onNavigate={onNavigate} />
      ))}
    </ul>
  )
}

export function SidebarDocuments({ onNavigate }: { onNavigate?: () => void }) {
  const openManager = useLayoutStore((state) => state.setDocumentsSheetOpen)
  return (
    <section aria-labelledby="sidebar-documents" className="flex h-[34%] min-h-0 flex-col gap-1">
      <div className="flex items-center justify-between px-2">
        <h2 id="sidebar-documents" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Documents
        </h2>
        <button
          type="button"
          onClick={() => {
            onNavigate?.()
            openManager(true)
          }}
          className="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-violet-soft hover:bg-white/5 focus-visible:outline-2"
        >
          <Settings2 className="size-3" aria-hidden="true" />
          Manage
        </button>
      </div>
      <div className="min-h-0 overflow-y-auto">
        <DocumentRows onNavigate={onNavigate} />
      </div>
    </section>
  )
}
