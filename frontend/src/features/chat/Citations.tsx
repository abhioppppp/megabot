import { FileText } from 'lucide-react'
import { createContext, useContext, type ReactNode } from 'react'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { Citation } from '@/features/chat/chatApi'
import { sourceLabel } from '@/features/chat/retrievalOptions'

export type OpenSource = (citation: Citation) => void

interface CitationContextValue {
  citations: Citation[]
  openSource: OpenSource
}

const CitationContext = createContext<CitationContextValue | null>(null)

export function CitationProvider({
  citations,
  openSource,
  children,
}: CitationContextValue & { children: ReactNode }) {
  return <CitationContext value={{ citations, openSource }}>{children}</CitationContext>
}

export function CitationChip({ n }: { n: number }) {
  const context = useContext(CitationContext)
  const citation = context?.citations.find((item) => item.n === n)
  if (context === null || citation === undefined) {
    return <span>[{n}]</span>
  }
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            type="button"
            onClick={() => context.openSource(citation)}
            aria-label={`Source ${n}: ${sourceLabel(citation)}`}
            className="ml-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-violet/10 px-1 align-super text-[0.65rem] leading-none font-semibold text-violet-soft hover:bg-violet/20 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          />
        }
      >
        {n}
      </TooltipTrigger>
      <TooltipContent className="block max-w-sm">
        <span className="block font-semibold">{sourceLabel(citation)}</span>
        <span className="mt-1 block">{citation.snippet}</span>
      </TooltipContent>
    </Tooltip>
  )
}

export function SourcesList({ citations, openSource }: CitationContextValue) {
  if (citations.length === 0) {
    return null
  }
  const ordered = [...citations].sort((left, right) => left.n - right.n)
  return (
    <section aria-label="Sources" className="mt-3 grid gap-1.5 border-t border-border pt-3">
      <h4 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">Sources</h4>
      <ol className="grid gap-1">
        {ordered.map((citation) => (
          <li key={citation.n}>
            <button
              type="button"
              onClick={() => openSource(citation)}
              className="flex w-full items-start gap-2 rounded-md px-2 py-1 text-left text-sm hover:bg-muted"
            >
              <span className="mt-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-violet/10 px-1 text-[0.65rem] font-semibold text-violet-soft">
                {citation.n}
              </span>
              <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <span className="min-w-0">
                <span className="block truncate font-medium">{sourceLabel(citation)}</span>
                <span className="line-clamp-1 text-xs text-muted-foreground">{citation.snippet}</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}
