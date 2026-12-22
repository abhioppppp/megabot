import { Badge, Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import {
  decisionSummary,
  formatPath,
  hintText,
  type GraphCandidateView,
  type RetrievalDecisionView,
} from '@/features/trace/retrievalDecisionView'
import type { TraceStep } from '@/features/trace/traceSteps'

const CHIP = 'border-route-documents/40 bg-route-documents/10 text-route-documents'

function candidateLabel(candidate: GraphCandidateView): string {
  const where = candidate.filename ?? `chunk ${candidate.chunkId}`
  return `${where} · ${candidate.hop === 1 ? '1 hop' : `${candidate.hop} hops`}`
}

function CandidateRow({ candidate }: { candidate: GraphCandidateView }) {
  return (
    <li className="border-t border-trace-border/70 py-1 first:border-t-0" data-testid="graph-candidate">
      <div className="flex items-center gap-1.5">
        <span className="font-medium" data-testid="graph-path">{formatPath(candidate.path)}</span>
        {candidate.chosen && <Badge className={CHIP}>in context</Badge>}
        {candidate.linksFoundChunk && <Badge className={CHIP}>links a found passage</Badge>}
      </div>
      <div className="text-muted-foreground">{candidateLabel(candidate)}</div>
    </li>
  )
}

function decisionFacts(view: RetrievalDecisionView): [string, string][] {
  const facts: [string, string][] = [
    ['Decision', view.mode === 'graph' ? 'graph' : 'normal'],
    ['Reason', view.reasonText],
    ['Multi-hop hint', hintText(view)],
  ]
  if (view.entities.length > 0) facts.push(['Question entities', view.entities.join(', ')])
  if (view.hubs.length > 0) facts.push(['Skipped hubs', view.hubs.join(', ')])
  if (view.mode === 'graph') {
    facts.push(['Slots', `${view.normalSlots ?? 0} normal · ${view.graphSlotsUsed} graph · ${view.graphSlotsReturned} returned`])
  }
  return facts
}

export function RetrievalDecisionCard({ step, view }: { step: TraceStep; view: RetrievalDecisionView }) {
  return (
    <StepCardFrame
      title="Retrieval decision"
      tone="documents"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      defaultExpanded={view.mode === 'graph'}
      summary={decisionSummary(view)}
    >
      <Facts items={decisionFacts(view)} />
      {view.candidates.length > 0 && (
        <div className="mt-2">
          <p className="text-muted-foreground">
            Entity paths ({view.candidateCount} {view.candidateCount === 1 ? 'candidate' : 'candidates'})
          </p>
          <ul className="mt-1">
            {view.candidates.map((candidate) => (
              <CandidateRow key={candidate.chunkId} candidate={candidate} />
            ))}
          </ul>
        </div>
      )}
    </StepCardFrame>
  )
}
