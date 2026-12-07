import { Database, ExternalLink, FileText, Wrench } from 'lucide-react'

import type { Citation, SqlResultExtra, WebLink } from '@/features/chat/chatApi'
import type { OpenSource } from '@/features/chat/Citations'
import { sourceLabel } from '@/features/chat/retrievalOptions'
import { describeValue } from '@/features/trace/format'

export interface ToolCallChip {
  tool: string
  args: Record<string, unknown>
}

interface SourceChipsProps {
  citations: Citation[]
  extra: SqlResultExtra | null
  tools: ToolCallChip[]
  links?: WebLink[]
  openSource: OpenSource
}

const CHIP = 'inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs'

function argumentsText(args: Record<string, unknown>): string {
  return Object.entries(args)
    .map(([key, value]) => `${key}: ${describeValue(value)}`)
    .join(', ')
}

export function SourceChips({ citations, extra, tools, links = [], openSource }: SourceChipsProps) {
  const ordered = [...citations].sort((left, right) => left.n - right.n)
  if (ordered.length === 0 && extra === null && tools.length === 0 && links.length === 0) {
    return null
  }
  return (
    <ul aria-label="Sources" className="flex flex-wrap gap-1.5">
      {ordered.map((citation) => (
        <li key={`doc-${citation.n}`} className="max-w-full">
          <button
            type="button"
            onClick={() => openSource(citation)}
            title={citation.snippet}
            className={`${CHIP} border-route-documents/40 bg-route-documents/10 text-route-documents hover:bg-route-documents/20`}
          >
            <span className="font-semibold tabular-nums">{citation.n}</span>
            <FileText className="size-3 shrink-0" aria-hidden="true" />
            <span className="min-w-0 truncate">{sourceLabel(citation)}</span>
          </button>
        </li>
      ))}
      {extra !== null && extra.sql !== '' && (
        <li className="max-w-full">
          <span title={extra.sql} className={`${CHIP} border-route-data/40 bg-route-data/10 text-route-data`}>
            <Database className="size-3 shrink-0" aria-hidden="true" />
            <code className="min-w-0 truncate font-mono text-[0.7rem]">{extra.sql}</code>
          </span>
        </li>
      )}
      {links.map((link) => (
        <li key={`link-${link.url}`} className="max-w-full">
          <a
            href={link.url}
            target="_blank"
            rel="noopener noreferrer"
            title={link.url}
            className={`${CHIP} border-route-tool/40 bg-route-tool/10 text-route-tool hover:bg-route-tool/20`}
          >
            <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
            <span className="min-w-0 truncate">{link.title}</span>
            <span className="sr-only">(opens Wikipedia in a new tab)</span>
          </a>
        </li>
      ))}
      {tools.map((tool) => (
        <li key={`tool-${tool.tool}`} className="max-w-full">
          <span title={argumentsText(tool.args)} className={`${CHIP} border-route-tool/40 bg-route-tool/10 text-route-tool`}>
            <Wrench className="size-3 shrink-0" aria-hidden="true" />
            <span className="font-medium">{tool.tool}</span>
            {Object.keys(tool.args).length > 0 && (
              <span className="min-w-0 truncate font-mono text-[0.68rem] opacity-80">{argumentsText(tool.args)}</span>
            )}
          </span>
        </li>
      ))}
    </ul>
  )
}
