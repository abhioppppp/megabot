import { Database, ExternalLink, FileText } from 'lucide-react'
import type { ReactElement } from 'react'

import { Button } from '@/components/kit/Button'
import { HoverCard, HoverCardContent, HoverCardTrigger } from '@/components/ui/hover-card'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { Citation, SqlResultExtra } from '@/features/chat/chatApi'
import { sqlPreview } from '@/features/chat/sqlPreview'

const HOVER_OPEN_DELAY_MS = 250
const HOVER_CLOSE_DELAY_MS = 150

interface CitationPreviewProps {
  citation: Citation
  onOpen: () => void
  children: ReactElement
}

export function CitationPreview({ citation, onOpen, children }: CitationPreviewProps) {
  return (
    <HoverCard openDelay={HOVER_OPEN_DELAY_MS} closeDelay={HOVER_CLOSE_DELAY_MS}>
      <HoverCardTrigger asChild>{children}</HoverCardTrigger>
      <HoverCardContent align="start" className="glass-strong grid w-80 gap-2.5 p-3.5">
        <div className="flex items-start gap-2">
          <span className="mt-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-route-documents/15 px-1 text-3xs font-semibold text-route-documents">
            {citation.n}
          </span>
          <div className="grid min-w-0 gap-0.5">
            <p className="flex items-center gap-1.5 text-sm font-medium">
              <FileText className="size-3.5 shrink-0 text-route-documents" aria-hidden="true" />
              <span className="truncate">{citation.filename}</span>
            </p>
            {citation.page !== null && <p className="text-xs text-muted-foreground">Page {citation.page}</p>}
          </div>
        </div>
        <blockquote className="line-clamp-6 border-l-2 border-route-documents/50 pl-2.5 text-xs leading-relaxed text-foreground/85">
          {citation.snippet}
        </blockquote>
        <Button variant="ghost" size="xs" className="w-fit" onClick={onOpen}>
          <ExternalLink aria-hidden="true" />
          Open full source
        </Button>
      </HoverCardContent>
    </HoverCard>
  )
}

function PreviewTable({ result }: { result: SqlResultExtra }) {
  const preview = sqlPreview(result)
  if (preview.columns.length === 0) {
    return <p className="text-xs text-muted-foreground">The query returned no columns.</p>
  }
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <table className="w-full text-left text-2xs">
        <thead className="bg-white/[0.04] text-muted-foreground">
          <tr>
            {preview.columns.map((column) => (
              <th key={column} scope="col" className="px-2 py-1 font-medium whitespace-nowrap">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {preview.rows.map((row, rowIndex) => (
            <tr key={rowIndex} className="border-t border-border">
              {row.map((cell, cellIndex) => (
                <td key={cellIndex} className="max-w-32 truncate px-2 py-1 font-mono">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function SqlSourcePreview({ result }: { result: SqlResultExtra }) {
  const preview = sqlPreview(result)
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-route-data/40 bg-route-data/10 px-2.5 py-1 text-xs text-route-data hover:bg-route-data/20"
        >
          <Database className="size-3 shrink-0" aria-hidden="true" />
          <span className="sr-only">SQL query: </span>
          <code className="min-w-0 truncate font-mono text-2xs">{result.sql}</code>
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="glass-strong grid w-[min(28rem,90vw)] gap-3 p-3.5">
        <p className="flex items-center gap-1.5 text-sm font-medium">
          <Database className="size-3.5 text-route-data" aria-hidden="true" />
          Query on your data
        </p>
        <pre className="max-h-40 overflow-auto rounded-md border border-trace-border bg-trace p-2.5 font-mono text-2xs leading-relaxed whitespace-pre-wrap">
          {result.sql}
        </pre>
        {result.error === null ? <PreviewTable result={result} /> : <p className="text-xs text-destructive">{result.error}</p>}
        <p className="text-2xs text-muted-foreground">{preview.summary}</p>
      </PopoverContent>
    </Popover>
  )
}
