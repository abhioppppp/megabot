import { Eye, FileText, RotateCcw, X } from 'lucide-react'
import { toast } from 'sonner'

import { StatusBadge, type StatusTone } from '@/components/kit/Badge'
import { Button, IconButton } from '@/components/kit/Button'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { formatBytes } from '@/features/documents/format'
import { KindBadge } from '@/features/documents/KindBadge'
import { pipelineStages, pipelineSummary } from '@/features/documents/pipeline'
import { PipelineSteps } from '@/features/documents/PipelineSteps'
import { useDocuments, useReindexDocument } from '@/features/documents/queries'
import { useDocumentUploads } from '@/features/documents/useDocumentUploads'
import { cn } from '@/lib/utils'
import { isUploadBusy, useUploadStore, type UploadEntry, type UploadPhase } from '@/stores/uploadStore'

const PHASE_BADGE: Record<Exclude<UploadPhase, 'created'>, { tone: StatusTone; label: string }> = {
  invalid: { tone: 'error', label: 'Not uploaded' },
  waiting: { tone: 'pending', label: 'Waiting' },
  uploading: { tone: 'running', label: 'Uploading' },
  failed: { tone: 'error', label: 'Upload failed' },
  duplicate: { tone: 'info', label: 'Duplicate' },
  rejected: { tone: 'error', label: 'Rejected' },
}

function documentTone(document: DocumentItem): StatusTone {
  switch (document.status) {
    case 'ready':
      return 'success'
    case 'failed':
      return 'error'
    case 'processing':
      return 'running'
    case 'queued':
    case 'uploaded':
      return 'pending'
  }
}

function UploadProgress({ entry }: { entry: UploadEntry }) {
  const percent = Math.round(entry.progress * 100)
  return (
    <div
      role="progressbar"
      aria-label={`Uploading ${entry.filename}`}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      className="h-1.5 overflow-hidden rounded-full bg-white/8"
    >
      <div
        className={cn('h-full rounded-full bg-violet transition-[width] motion-base', entry.phase === 'waiting' && 'opacity-0')}
        style={{ width: `${percent}%` }}
      />
    </div>
  )
}

interface ProcessingStatusProps {
  document: DocumentItem
  onOpenDetails: (documentId: string) => void
}

function ProcessingStatus({ document, onOpenDetails }: ProcessingStatusProps) {
  const reindex = useReindexDocument()
  const stages = pipelineStages(document)
  const failed = document.status === 'failed'

  function retryProcessing() {
    reindex.mutate(
      { documentId: document.id },
      { onError: (error) => toast.error(`Could not retry ${document.filename}`, { description: error.message }) },
    )
  }

  if (document.status === 'ready') {
    return (
      <div className="flex flex-wrap items-center gap-2 pl-6">
        <KindBadge document={document} />
        <Button variant="ghost" size="xs" onClick={() => onOpenDetails(document.id)}>
          <Eye aria-hidden="true" />
          Preview
        </Button>
      </div>
    )
  }

  return (
    <div className="grid gap-2">
      <PipelineSteps stages={stages} />
      {failed && document.error !== null && <p className="text-xs break-words text-destructive">{document.error}</p>}
      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {failed && (
          <Button variant="outline" size="xs" loading={reindex.isPending} onClick={retryProcessing}>
            {reindex.isPending ? null : <RotateCcw aria-hidden="true" />}
            Retry processing
          </Button>
        )}
      </div>
    </div>
  )
}

interface UploadRowProps {
  entry: UploadEntry
  document: DocumentItem | undefined
  onOpenDetails: (documentId: string) => void
}

function UploadBadge({ entry, document }: { entry: UploadEntry; document: DocumentItem | undefined }) {
  if (entry.phase !== 'created') {
    const badge = PHASE_BADGE[entry.phase]
    const label = entry.phase === 'uploading' ? `${badge.label} ${Math.round(entry.progress * 100)}%` : badge.label
    return <StatusBadge tone={badge.tone}>{label}</StatusBadge>
  }
  if (document === undefined) {
    return <StatusBadge tone="neutral">Removed</StatusBadge>
  }
  return <StatusBadge tone={documentTone(document)}>{pipelineSummary(pipelineStages(document))}</StatusBadge>
}

function UploadRow({ entry, document, onOpenDetails }: UploadRowProps) {
  const { retry } = useDocumentUploads()
  const remove = useUploadStore((state) => state.remove)
  const busy = isUploadBusy(entry)
  return (
    <li className="rise-in grid gap-2 rounded-xl border border-glass-border bg-glass px-3 py-2.5">
      <div className="flex min-w-0 items-center gap-2">
        <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-sm font-medium" title={entry.filename}>
          {entry.filename}
        </span>
        <span className="hidden shrink-0 text-xs text-muted-foreground tabular-nums sm:inline">{formatBytes(entry.size)}</span>
        <UploadBadge entry={entry} document={document} />
        {entry.phase === 'failed' && (
          <IconButton label={`Retry uploading ${entry.filename}`} icon={<RotateCcw />} size="xs" onClick={() => retry(entry.id)} />
        )}
        {!busy && (
          <IconButton label={`Dismiss ${entry.filename}`} icon={<X />} size="xs" onClick={() => remove(entry.id)} />
        )}
      </div>
      {busy && <UploadProgress entry={entry} />}
      {entry.message !== null && (
        <p className={cn('text-xs break-words', entry.phase === 'duplicate' ? 'text-muted-foreground' : 'text-destructive')}>
          {entry.message}
        </p>
      )}
      {entry.phase === 'created' && document !== undefined && (
        <ProcessingStatus document={document} onOpenDetails={onOpenDetails} />
      )}
    </li>
  )
}

export function UploadList({ onOpenDetails }: { onOpenDetails: (documentId: string) => void }) {
  const entries = useUploadStore((state) => state.entries)
  const clearSettled = useUploadStore((state) => state.clearSettled)
  const { data: documents } = useDocuments()
  if (entries.length === 0) {
    return null
  }
  const byId = new Map((documents ?? []).map((document) => [document.id, document]))
  const settledCount = entries.filter((entry) => !isUploadBusy(entry)).length
  return (
    <section aria-label="Uploads" className="grid gap-2">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold tracking-[0.14em] text-muted-foreground uppercase">Uploads</h2>
        {settledCount > 0 && (
          <Button variant="ghost" size="xs" onClick={clearSettled}>
            Clear finished
          </Button>
        )}
      </div>
      <ul className="grid gap-2">
        {entries.map((entry) => (
          <UploadRow
            key={entry.id}
            entry={entry}
            document={entry.documentId === null ? undefined : byId.get(entry.documentId)}
            onOpenDetails={onOpenDetails}
          />
        ))}
      </ul>
    </section>
  )
}
