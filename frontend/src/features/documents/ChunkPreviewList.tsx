import { LoadingRegion, SkeletonText } from '@/components/kit/Skeleton'
import { ErrorState } from '@/components/kit/States'
import type { SourceChunkPreview } from '@/features/documents/documentsApi'
import { useChunkPreview } from '@/features/documents/queries'

function ChunkCard({ chunk, position }: { chunk: SourceChunkPreview; position: number }) {
  const location = [chunk.page === null ? null : `Page ${chunk.page}`, chunk.heading_path.join(' › ') || null]
    .filter((part): part is string => part !== null)
    .join(' · ')
  return (
    <li className="grid gap-1.5 rounded-xl border border-glass-border bg-glass p-3">
      <div className="flex items-baseline gap-2 text-2xs text-muted-foreground">
        <span className="font-mono text-route-documents">#{position}</span>
        {location !== '' && <span className="truncate">{location}</span>}
      </div>
      <p className="line-clamp-6 text-sm leading-relaxed whitespace-pre-line text-foreground/90">{chunk.content}</p>
    </li>
  )
}

export function ChunkPreviewList({ documentId, total }: { documentId: string; total: number }) {
  const { data, isPending, isError, error, refetch, isRefetching } = useChunkPreview(documentId, total > 0)
  if (total === 0) {
    return <p className="text-sm text-muted-foreground">No text was indexed for this file.</p>
  }
  if (isPending) {
    return (
      <LoadingRegion label="Loading text chunks">
        <SkeletonText lines={4} />
      </LoadingRegion>
    )
  }
  if (isError) {
    return <ErrorState title="Could not load the text" message={error.message} onRetry={() => void refetch()} retrying={isRefetching} compact />
  }
  const remaining = data.total - data.chunks.length
  return (
    <div className="grid gap-2">
      <ol className="grid gap-2" aria-label="First text chunks">
        {data.chunks.map((chunk, index) => (
          <ChunkCard key={chunk.chunk_id} chunk={chunk} position={index + 1} />
        ))}
      </ol>
      {remaining > 0 && <p className="text-xs text-muted-foreground">and {remaining} more chunks</p>}
    </div>
  )
}
