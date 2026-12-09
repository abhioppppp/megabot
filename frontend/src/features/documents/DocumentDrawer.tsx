import { AlertCircle, CheckCircle2, Clock, FileStack, RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { Button } from '@/components/kit/Button'
import { LoadingRegion, SkeletonText } from '@/components/kit/Skeleton'
import { EmptyState, ErrorState } from '@/components/kit/States'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ChunkPreviewList } from '@/features/documents/ChunkPreviewList'
import type { DocumentDetails, DocumentItem, IngestionLogEntry, RouteOverrideChoice } from '@/features/documents/documentsApi'
import { documentKind } from '@/features/documents/documentKind'
import { formatBytes, formatConfidence, formatUploadedAt } from '@/features/documents/format'
import { KindBadge } from '@/features/documents/KindBadge'
import { pipelineStages } from '@/features/documents/pipeline'
import { PipelineSteps } from '@/features/documents/PipelineSteps'
import { isInProgress, useDocumentDetails } from '@/features/documents/queries'
import { TypeBadge } from '@/features/documents/RouteBadges'
import { StatusChip } from '@/features/documents/StatusChip'
import { TablePreview } from '@/features/documents/TablePreview'
import { cn } from '@/lib/utils'

const OVERRIDE_CHOICES: readonly { value: RouteOverrideChoice; label: string }[] = [
  { value: 'auto', label: 'Automatic' },
  { value: 'structured', label: 'Structured' },
  { value: 'unstructured', label: 'Unstructured' },
]

const DECIDED_BY_LABELS: Record<string, string> = {
  rules: 'rules',
  llm: 'router model',
  override: 'manual override',
  fallback: 'rules (router model failed)',
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h3 className="text-2xs font-semibold tracking-[0.14em] text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  )
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium tabular-nums">{value}</dd>
    </div>
  )
}

function decidedBy(log: IngestionLogEntry[]): string {
  const routeEntry = log.find((entry) => entry.step === 'route_document' && entry.status === 'ok')
  const source = routeEntry?.detail.decided_by
  return typeof source === 'string' ? (DECIDED_BY_LABELS[source] ?? source) : '—'
}

interface OverrideControlProps {
  document: DocumentItem
  isPending: boolean
  onReindex: (choice: RouteOverrideChoice) => void
}

function OverrideControl({ document, isPending, onReindex }: OverrideControlProps) {
  const [choice, setChoice] = useState<RouteOverrideChoice>(document.route_override ?? 'auto')
  const busy = isInProgress(document) || isPending
  return (
    <div className="grid gap-2">
      <div className="grid grid-cols-3 gap-1 rounded-lg bg-white/5 p-1" role="radiogroup" aria-label="Route">
        {OVERRIDE_CHOICES.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={choice === option.value}
            onClick={() => setChoice(option.value)}
            className={cn(
              'rounded-md px-2 py-1 text-xs font-medium transition-colors motion-fast focus-visible:outline-2',
              choice === option.value ? 'bg-glass-strong text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
      <Button size="sm" variant="outline" loading={busy} onClick={() => onReindex(choice)}>
        {busy ? null : <RefreshCw aria-hidden="true" />}
        {busy ? 'Processing…' : 'Reindex with this route'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Automatic lets the router decide. Structured loads tables into SQL; unstructured indexes everything as text.
      </p>
    </div>
  )
}

function StepIcon({ status }: { status: IngestionLogEntry['status'] }) {
  if (status === 'ok') {
    return <CheckCircle2 className="size-3.5 text-green" aria-label="ok" />
  }
  if (status === 'deferred') {
    return <Clock className="size-3.5 text-amber" aria-label="deferred" />
  }
  return <AlertCircle className="size-3.5 text-destructive" aria-label="failed" />
}

function LogEntry({ entry }: { entry: IngestionLogEntry }) {
  const skipped = typeof entry.detail.skipped === 'string' ? entry.detail.skipped : null
  return (
    <li className="grid gap-0.5 text-xs">
      <div className="flex items-center gap-2">
        <StepIcon status={entry.status} />
        <span className="font-mono">{entry.step}</span>
        <span className="ml-auto text-muted-foreground tabular-nums">
          {entry.requests > 0 && `${entry.requests} req · `}
          {entry.duration_ms ?? 0} ms
        </span>
      </div>
      {skipped !== null && <p className="pl-5.5 text-muted-foreground">Skipped: {skipped}</p>}
      {entry.error !== null && <p className="pl-5.5 break-words text-destructive">{entry.error}</p>}
    </li>
  )
}

function ProseSection({ details }: { details: DocumentDetails }) {
  return (
    <Section title={`Text · ${details.chunk_count} chunks from ${details.parent_chunk_count} passages`}>
      <ChunkPreviewList documentId={details.document.id} total={details.chunk_count} />
    </Section>
  )
}

function PreviewTab({ details }: { details: DocumentDetails }) {
  const { document } = details
  const kind = documentKind(document)
  if (document.status !== 'ready') {
    return (
      <EmptyState
        icon={FileStack}
        compact
        title={document.status === 'failed' ? 'Nothing was stored' : 'Still processing'}
        description={
          document.status === 'failed'
            ? 'Processing failed, so there is nothing to preview. See the Processing tab.'
            : 'The preview appears when processing finishes.'
        }
      />
    )
  }
  return (
    <div className="grid gap-6">
      {(kind === 'table' || kind === 'hybrid') && (
        <Section title={`Tables · ${details.tables.length}`}>
          {details.tables.map((table) => (
            <TablePreview key={table.table_name} table={table} />
          ))}
        </Section>
      )}
      {(kind === 'prose' || kind === 'hybrid') && <ProseSection details={details} />}
    </div>
  )
}

interface ProcessingTabProps {
  details: DocumentDetails
  isReindexing: boolean
  onReindex: (choice: RouteOverrideChoice) => void
}

function ProcessingTab({ details, isReindexing, onReindex }: ProcessingTabProps) {
  const { document } = details
  return (
    <div className="grid gap-6">
      <Section title="Pipeline">
        <PipelineSteps stages={pipelineStages(document, details.ingestion_log)} />
        {document.error !== null && <p className="text-sm break-words text-destructive">{document.error}</p>}
      </Section>
      <Section title="Routing">
        <dl className="grid gap-1.5">
          <Fact label="Detected" value={<TypeBadge document={document} />} />
          <Fact label="Confidence" value={formatConfidence(document.router_confidence) || '—'} />
          <Fact label="Decided by" value={decidedBy(details.ingestion_log)} />
          <Fact label="Model requests spent" value={details.requests_spent} />
        </dl>
        {details.router_reason !== null && <p className="rounded-lg bg-white/5 p-2.5 text-sm">{details.router_reason}</p>}
      </Section>
      <Section title="Override">
        <OverrideControl
          key={document.route_override ?? 'auto'}
          document={document}
          isPending={isReindexing}
          onReindex={onReindex}
        />
      </Section>
      {details.ingestion_log.length > 0 && (
        <Section title="Step log">
          <ul className="grid gap-2">
            {details.ingestion_log.map((entry, index) => (
              <LogEntry key={`${entry.step}-${index}`} entry={entry} />
            ))}
          </ul>
        </Section>
      )}
    </div>
  )
}

function DetailsBody({ details, isReindexing, onReindex }: ProcessingTabProps) {
  const { document } = details
  return (
    <div className="grid gap-4 px-4 pb-6">
      <div className="flex flex-wrap items-center gap-2">
        <StatusChip document={document} />
        <KindBadge document={document} />
        <span className="text-xs text-muted-foreground">
          {formatBytes(document.size_bytes)} · {formatUploadedAt(document.created_at)}
        </span>
      </div>
      <Tabs defaultValue={document.status === 'ready' ? 'preview' : 'processing'}>
        <TabsList className="w-full">
          <TabsTrigger value="preview">Preview</TabsTrigger>
          <TabsTrigger value="processing">Processing</TabsTrigger>
        </TabsList>
        <TabsContent value="preview" className="pt-3">
          <PreviewTab details={details} />
        </TabsContent>
        <TabsContent value="processing" className="pt-3">
          <ProcessingTab details={details} isReindexing={isReindexing} onReindex={onReindex} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

interface DocumentDrawerProps {
  documentId: string | null
  isReindexing: boolean
  onClose: () => void
  onReindex: (document: DocumentItem, choice: RouteOverrideChoice) => void
}

export function DocumentDrawer({ documentId, isReindexing, onClose, onReindex }: DocumentDrawerProps) {
  const { data: details, isPending, isError, error, refetch, isRefetching } = useDocumentDetails(documentId)
  return (
    <Sheet open={documentId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle className="truncate pr-6 font-heading">{details?.document.filename ?? 'Document'}</SheetTitle>
          <SheetDescription>
            {details === undefined ? 'Loading details…' : `Version ${details.document.version}`}
          </SheetDescription>
        </SheetHeader>
        {isError && (
          <div className="px-4">
            <ErrorState title="Could not load this document" message={error.message} onRetry={() => void refetch()} retrying={isRefetching} compact />
          </div>
        )}
        {isPending && documentId !== null && (
          <LoadingRegion label="Loading document details" className="px-4">
            <SkeletonText lines={6} />
          </LoadingRegion>
        )}
        {details !== undefined && (
          <DetailsBody
            details={details}
            isReindexing={isReindexing}
            onReindex={(choice) => onReindex(details.document, choice)}
          />
        )}
      </SheetContent>
    </Sheet>
  )
}
