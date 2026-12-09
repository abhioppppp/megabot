import { useCitations } from '@/features/chat/citationContext'
import { sourceLabel } from '@/features/chat/retrievalOptions'
import { CitationPreview } from '@/features/chat/SourcePreviews'

export function CitationChip({ n }: { n: number }) {
  const context = useCitations()
  const citation = context?.citations.find((item) => item.n === n)
  if (context === null || citation === undefined) {
    return <span>[{n}]</span>
  }
  return (
    <CitationPreview citation={citation} onOpen={() => context.openSource(citation)}>
      <button
        type="button"
        onClick={() => context.openSource(citation)}
        aria-label={`Source ${n}: ${sourceLabel(citation)}`}
        className="ml-0.5 inline-flex h-4 min-w-4 items-center justify-center rounded bg-route-documents/15 px-1 align-super text-3xs leading-none font-semibold text-route-documents transition-colors motion-fast hover:bg-route-documents/25 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        {n}
      </button>
    </CitationPreview>
  )
}
