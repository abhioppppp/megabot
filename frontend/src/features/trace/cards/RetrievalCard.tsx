import { Badge, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import type { RetrievalHitRow } from '@/features/trace/traceTimeline'
import type { TraceStep } from '@/features/trace/traceSteps'

function count(value: unknown): number {
  return typeof value === 'number' ? value : 0
}

function rank(value: number | null): string {
  return value === null ? '—' : `#${value}`
}

function location(hit: RetrievalHitRow): string {
  if (hit.filename === null) {
    return `chunk ${hit.chunkId}`
  }
  return hit.page === null ? hit.filename : `${hit.filename} p.${hit.page}`
}

export function RetrievalCard({ step, hits }: { step: TraceStep; hits: RetrievalHitRow[] }) {
  const top = Math.max(...hits.map((hit) => hit.fusedScore), 0)
  const cited = hits.filter((hit) => hit.cited).length
  return (
    <StepCardFrame
      title="Retrieval"
      tone="documents"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      defaultExpanded={hits.length > 0}
      summary={`${hits.length} hits · ${count(step.output.vector_hits)} vector · ${count(step.output.keyword_hits)} keyword${cited > 0 ? ` · ${cited} cited` : ''}`}
    >
      {hits.length === 0 ? (
        <p className="text-muted-foreground">No passages matched.</p>
      ) : (
        <table className="w-full table-fixed border-collapse text-left">
          <caption className="sr-only">Retrieved passages with their ranks and fused score</caption>
          <thead className="text-muted-foreground">
            <tr>
              <th scope="col" className="w-[42%] pb-1 font-normal">File</th>
              <th scope="col" className="pb-1 font-normal">Vec</th>
              <th scope="col" className="pb-1 font-normal">Kw</th>
              <th scope="col" className="w-[28%] pb-1 font-normal">Fused</th>
              <th scope="col" className="pb-1 font-normal"><span className="sr-only">Cited</span></th>
            </tr>
          </thead>
          <tbody>
            {hits.map((hit) => (
              <tr key={hit.chunkId} className="border-t border-trace-border/70">
                <td className="truncate py-1 pr-2" title={location(hit)}>{location(hit)}</td>
                <td className="py-1 tabular-nums">{rank(hit.vectorRank)}</td>
                <td className="py-1 tabular-nums">{rank(hit.keywordRank)}</td>
                <td className="py-1 pr-2" title={`fused score ${hit.fusedScore}`}>
                  <span className="flex items-center gap-1.5">
                    <span className="h-1.5 flex-1 rounded-full bg-white/5">
                      <span
                        className="block h-full rounded-full bg-route-documents"
                        style={{ width: `${top > 0 ? Math.max(6, (hit.fusedScore / top) * 100) : 0}%` }}
                      />
                    </span>
                    <span className="w-9 text-right text-[0.64rem] text-muted-foreground tabular-nums">{hit.fusedScore.toFixed(3)}</span>
                  </span>
                </td>
                <td className="py-1 text-right">
                  {hit.cited && <Badge className="border-route-documents/40 bg-route-documents/10 text-route-documents">cited</Badge>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </StepCardFrame>
  )
}
