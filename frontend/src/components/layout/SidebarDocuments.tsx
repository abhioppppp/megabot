import { ChevronRight, FileText, LoaderCircle } from 'lucide-react'
import { useId } from 'react'

import { documentsButtonDescription, summarizeDocuments } from '@/components/layout/sidebarDocumentsSummary'
import { useDocuments } from '@/features/documents/queries'
import { useLayoutStore } from '@/stores/layoutStore'

export function SidebarDocuments({ onNavigate }: { onNavigate?: () => void }) {
  const openManager = useLayoutStore((state) => state.setDocumentsSheetOpen)
  const { data: documents } = useDocuments()
  const summary = documents === undefined ? null : summarizeDocuments(documents)
  const descriptionId = useId()

  return (
    <button
      type="button"
      aria-haspopup="dialog"
      aria-describedby={summary === null ? undefined : descriptionId}
      onClick={() => {
        onNavigate?.()
        openManager(true)
      }}
      className="group flex w-full min-w-0 items-center gap-2 rounded-lg border border-glass-border px-2.5 py-2 text-sm transition-colors motion-fast hover:bg-sidebar-accent focus-visible:outline-2"
    >
      <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate text-left">Documents</span>
      {summary !== null && summary.inProgress > 0 && (
        <span className="flex shrink-0 items-center gap-1 text-2xs text-primary" aria-hidden="true">
          <LoaderCircle className="size-3 motion-safe:animate-spin" />
          {summary.inProgress}
        </span>
      )}
      {summary !== null && (
        <span className="shrink-0 rounded-sm bg-tint/[0.06] px-1.5 text-2xs text-muted-foreground tabular-nums" aria-hidden="true">
          {summary.total}
        </span>
      )}
      <ChevronRight
        className="size-3.5 shrink-0 text-muted-foreground transition-transform motion-fast group-hover:translate-x-0.5"
        aria-hidden="true"
      />
      {summary !== null && (
        <span id={descriptionId} hidden>
          {documentsButtonDescription(summary)}
        </span>
      )}
    </button>
  )
}
