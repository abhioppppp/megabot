import { useQuery } from '@tanstack/react-query'

import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { getSourceChunk, type Citation, type SourceChunk } from '@/features/chat/chatApi'
import { sourceLabel } from '@/features/chat/retrievalOptions'

function useSourceChunk(citation: Citation | null) {
  return useQuery({
    queryKey: ['source-chunk', citation?.document_id, citation?.chunk_id],
    queryFn: () => getSourceChunk(citation?.document_id ?? '', citation?.chunk_id ?? 0),
    enabled: citation !== null,
    retry: false,
    staleTime: Infinity,
  })
}

function SourceText({ chunk, snippet }: { chunk: SourceChunk; snippet: string }) {
  const start = chunk.content.indexOf(snippet.replace(/…$/, ''))
  if (start === -1) {
    return <p className="text-sm leading-relaxed whitespace-pre-wrap">{chunk.content}</p>
  }
  const end = start + snippet.replace(/…$/, '').length
  return (
    <p className="text-sm leading-relaxed whitespace-pre-wrap">
      {chunk.content.slice(0, start)}
      <mark className="rounded bg-warning/25 px-0.5 text-foreground">{chunk.content.slice(start, end)}</mark>
      {chunk.content.slice(end)}
    </p>
  )
}

function SourceBody({ citation }: { citation: Citation }) {
  const query = useSourceChunk(citation)
  if (query.isPending) {
    return <p className="text-sm text-muted-foreground">Loading the source…</p>
  }
  if (query.isError) {
    return <p className="text-sm text-destructive">{query.error.message}</p>
  }
  return (
    <div className="grid gap-3">
      {query.data.heading_path.length > 0 && (
        <p className="text-xs text-muted-foreground">{query.data.heading_path.join(' › ')}</p>
      )}
      <SourceText chunk={query.data} snippet={citation.snippet} />
    </div>
  )
}

interface SourceDrawerProps {
  citation: Citation | null
  onClose: () => void
}

export function SourceDrawer({ citation, onClose }: SourceDrawerProps) {
  return (
    <Sheet open={citation !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle className="truncate pr-6">
            {citation === null ? 'Source' : `[${citation.n}] ${citation.filename}`}
          </SheetTitle>
          <SheetDescription>{citation === null ? '' : sourceLabel(citation)}</SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-6">{citation !== null && <SourceBody citation={citation} />}</div>
      </SheetContent>
    </Sheet>
  )
}
