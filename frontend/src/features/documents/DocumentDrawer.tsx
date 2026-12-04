import { AlertCircle, CheckCircle2, Clock, RefreshCw } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import type {
  DatasetTable,
  DocumentDetails,
  DocumentItem,
  IngestionLogEntry,
  RouteOverrideChoice,
  SampleValue,
} from '@/features/documents/documentsApi'
import { isInProgress, useDocumentDetails } from '@/features/documents/queries'
import { formatConfidence } from '@/features/documents/format'
import { StoreBadge, TypeBadge } from '@/features/documents/RouteBadges'
import { StatusChip } from '@/features/documents/StatusChip'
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
      <h3 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  )
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium tabular-nums">{value}</span>
    </div>
  )
}

function decidedBy(log: IngestionLogEntry[]): string {
  const routeEntry = log.find((entry) => entry.step === 'route_document' && entry.status === 'ok')
  const source = routeEntry?.detail.decided_by
  return typeof source === 'string' ? (DECIDED_BY_LABELS[source] ?? source) : '—'
}

function currentChoice(document: DocumentItem): RouteOverrideChoice {
  return document.route_override ?? 'auto'
}

interface OverrideControlProps {
  document: DocumentItem
  isPending: boolean
  onReindex: (choice: RouteOverrideChoice) => void
}

function OverrideControl({ document, isPending, onReindex }: OverrideControlProps) {
  const [choice, setChoice] = useState<RouteOverrideChoice>(currentChoice(document))
  const busy = isInProgress(document) || isPending
  return (
    <div className="grid gap-2">
      <div className="grid grid-cols-3 gap-1 rounded-lg bg-muted p-1" role="radiogroup" aria-label="Route">
        {OVERRIDE_CHOICES.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={choice === option.value}
            onClick={() => setChoice(option.value)}
            className={cn(
              'rounded-md px-2 py-1 text-xs font-medium transition-colors',
              choice === option.value ? 'bg-background shadow-sm' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
      <Button size="sm" variant="outline" disabled={busy} onClick={() => onReindex(choice)}>
        <RefreshCw className={cn(busy && 'animate-spin')} />
        {busy ? 'Reindexing…' : 'Reindex with this route'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Automatic lets the router decide. Structured loads tables into SQL; unstructured indexes everything as text.
      </p>
    </div>
  )
}

function formatSample(value: SampleValue): string {
  return value === null ? '' : String(value)
}

function TableCard({ table }: { table: DatasetTable }) {
  const origin = table.sheet !== null ? `sheet ${table.sheet}` : table.page !== null ? `page ${table.page}` : ''
  return (
    <div className="grid gap-2 rounded-lg border border-border p-3">
      <div className="flex items-baseline justify-between gap-2">
        <code className="truncate text-xs font-semibold">{table.table_name}</code>
        <span className="shrink-0 text-xs text-muted-foreground">
          {origin && `${origin} · `}
          {table.row_count} rows
        </span>
      </div>
      <ul className="grid gap-0.5 text-xs">
        {table.columns.map((column) => (
          <li key={column.name} className="flex gap-2">
            <code className="font-medium">{column.name}</code>
            <span className="text-muted-foreground">{column.type}</span>
            {column.description !== null && <span className="truncate text-muted-foreground">— {column.description}</span>}
          </li>
        ))}
      </ul>
      {table.sample_rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-left text-muted-foreground">
              <tr>
                {table.columns.map((column) => (
                  <th key={column.name} className="px-1.5 py-1 font-medium whitespace-nowrap">
                    {column.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.sample_rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="border-t border-border">
                  {row.map((value, columnIndex) => (
                    <td key={columnIndex} className="max-w-40 truncate px-1.5 py-1 tabular-nums">
                      {formatSample(value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function StepIcon({ status }: { status: IngestionLogEntry['status'] }) {
  if (status === 'ok') {
    return <CheckCircle2 className="size-3.5 text-emerald-600" />
  }
  if (status === 'deferred') {
    return <Clock className="size-3.5 text-amber-600" />
  }
  return <AlertCircle className="size-3.5 text-destructive" />
}

function LogEntry({ entry }: { entry: IngestionLogEntry }) {
  const skipped = typeof entry.detail.skipped === 'string' ? entry.detail.skipped : null
  return (
    <li className="grid gap-0.5 text-xs">
      <div className="flex items-center gap-2">
        <StepIcon status={entry.status} />
        <span className="font-medium">{entry.step.replaceAll('_', ' ')}</span>
        <span className="ml-auto text-muted-foreground tabular-nums">
          {entry.requests > 0 && `${entry.requests} req · `}
          {entry.duration_ms ?? 0} ms
        </span>
      </div>
      {skipped !== null && <p className="pl-5.5 text-muted-foreground">Skipped: {skipped}</p>}
      {entry.error !== null && <p className="pl-5.5 text-destructive">{entry.error}</p>}
    </li>
  )
}

function DetailsBody({
  details,
  isReindexing,
  onReindex,
}: {
  details: DocumentDetails
  isReindexing: boolean
  onReindex: (choice: RouteOverrideChoice) => void
}) {
  const { document } = details
  return (
    <div className="grid gap-6 px-4 pb-6">
      <Section title="Routing">
        <div className="flex flex-wrap items-center gap-2">
          <StatusChip document={document} />
          <TypeBadge document={document} />
          <StoreBadge store={document.store} />
        </div>
        <Fact label="Confidence" value={formatConfidence(document.router_confidence) || '—'} />
        <Fact label="Decided by" value={decidedBy(details.ingestion_log)} />
        {details.router_reason !== null && (
          <p className="rounded-md bg-muted/60 p-2 text-sm">{details.router_reason}</p>
        )}
        {document.error !== null && <p className="text-sm text-destructive">{document.error}</p>}
      </Section>
      <Section title="Override">
        <OverrideControl key={document.route_override ?? 'auto'} document={document} isPending={isReindexing} onReindex={onReindex} />
      </Section>
      <Section title="Index">
        <Fact label="Text chunks" value={details.chunk_count} />
        <Fact label="Parent passages" value={details.parent_chunk_count} />
        <Fact label="SQL tables" value={details.tables.length} />
        <Fact label="OpenRouter requests spent" value={details.requests_spent} />
      </Section>
      {details.tables.length > 0 && (
        <Section title="Tables">
          {details.tables.map((table) => (
            <TableCard key={table.table_name} table={table} />
          ))}
        </Section>
      )}
      {details.ingestion_log.length > 0 && (
        <Section title="Ingestion steps">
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

interface DocumentDrawerProps {
  documentId: string | null
  isReindexing: boolean
  onClose: () => void
  onReindex: (document: DocumentItem, choice: RouteOverrideChoice) => void
}

export function DocumentDrawer({ documentId, isReindexing, onClose, onReindex }: DocumentDrawerProps) {
  const { data: details, isPending, isError, error } = useDocumentDetails(documentId)
  return (
    <Sheet open={documentId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-md">
        <SheetHeader>
          <SheetTitle className="truncate pr-6">{details?.document.filename ?? 'Document'}</SheetTitle>
          <SheetDescription>
            {details === undefined ? 'Loading details…' : `Version ${details.document.version}`}
          </SheetDescription>
        </SheetHeader>
        {isError && <p className="px-4 text-sm text-destructive">Could not load details: {error.message}</p>}
        {!isPending && details !== undefined && (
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
