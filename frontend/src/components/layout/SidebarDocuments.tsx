import { FileText, Settings2 } from 'lucide-react'
import { Link } from 'react-router'

import type { DocumentItem } from '@/features/documents/documentsApi'
import { documentKind, type DocumentKind } from '@/features/documents/documentKind'
import { useDocuments } from '@/features/documents/queries'
import { cn } from '@/lib/utils'

const KIND_STYLES: Record<DocumentKind, string> = {
  prose: 'border-route-documents/40 bg-route-documents/10 text-route-documents',
  table: 'border-route-data/40 bg-route-data/10 text-route-data',
  hybrid: 'border-violet-soft/40 bg-gradient-to-r from-route-documents/15 to-route-data/15 text-violet-soft',
}

function KindBadge({ kind }: { kind: DocumentKind }) {
  return (
    <span className={cn('rounded-full border px-1.5 py-px text-[0.68rem] font-medium', KIND_STYLES[kind])}>{kind}</span>
  )
}

function DocumentRow({ document }: { document: DocumentItem }) {
  const kind = documentKind(document)
  const ready = document.status === 'ready'
  return (
    <li className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm" title={document.filename}>
      <FileText className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className={cn('min-w-0 flex-1 truncate', !ready && 'text-muted-foreground')}>{document.filename}</span>
      {ready ? (
        kind !== null && <KindBadge kind={kind} />
      ) : (
        <span className="text-[0.68rem] text-muted-foreground">{document.status}</span>
      )}
    </li>
  )
}

function DocumentRows() {
  const { data: documents, isPending, isError } = useDocuments()
  if (isPending) {
    return <p className="px-2 py-1 text-xs text-muted-foreground">Loading documents…</p>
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
        <DocumentRow key={document.id} document={document} />
      ))}
    </ul>
  )
}

export function SidebarDocuments({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <section aria-labelledby="sidebar-documents" className="flex max-h-[34%] min-h-0 flex-col gap-1">
      <div className="flex items-center justify-between px-2">
        <h2 id="sidebar-documents" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Documents
        </h2>
        <Link
          to="/documents"
          onClick={onNavigate}
          className="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-violet-soft hover:bg-white/5"
        >
          <Settings2 className="size-3" aria-hidden="true" />
          Manage
        </Link>
      </div>
      <div className="min-h-0 overflow-y-auto">
        <DocumentRows />
      </div>
    </section>
  )
}
