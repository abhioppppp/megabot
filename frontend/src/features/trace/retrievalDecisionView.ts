export type RetrievalMode = 'normal' | 'graph'
export type PathOrigin = 'question' | 'found_passage'

export interface GraphCandidateView {
  chunkId: number
  hop: number
  path: string[]
  pathFrom: PathOrigin | null
  score: number | null
  chosen: boolean
  filename: string | null
}

export interface RetrievalDecisionView {
  mode: RetrievalMode
  reason: string
  reasonText: string
  hint: number | null
  threshold: number | null
  entities: string[]
  shortNames: string[]
  seedPassages: number
  candidates: GraphCandidateView[]
  candidateCount: number
  normalSlots: number | null
  graphSlotsUsed: number
}

export const PATH_SEPARATOR = ' → '

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function asTexts(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
}

export function formatPath(path: string[]): string {
  return path.join(PATH_SEPARATOR)
}

export function contextFilenames(contextOutput: Record<string, unknown> | null): Map<number, string> {
  const names = new Map<number, string>()
  const sources = contextOutput?.sources
  if (!Array.isArray(sources)) {
    return names
  }
  for (const source of sources.map(asRecord)) {
    const chunkId = asNumber(source.chunk_id)
    if (chunkId !== null && typeof source.filename === 'string') {
      names.set(chunkId, source.filename)
    }
  }
  return names
}

function readCandidate(value: unknown, filenames: Map<number, string>): GraphCandidateView[] {
  const record = asRecord(value)
  const chunkId = asNumber(record.chunk_id)
  const hop = asNumber(record.hop)
  if (chunkId === null || hop === null) {
    return []
  }
  return [
    {
      chunkId,
      hop,
      path: asTexts(record.path),
      pathFrom: record.path_from === 'question' || record.path_from === 'found_passage' ? record.path_from : null,
      score: asNumber(record.score),
      chosen: record.chosen === true,
      filename: filenames.get(chunkId) ?? null,
    },
  ]
}

export function retrievalDecisionFromData(
  data: Record<string, unknown>,
  contextOutput: Record<string, unknown> | null = null,
): RetrievalDecisionView | null {
  if (data.decision !== 'normal' && data.decision !== 'graph') {
    return null
  }
  const filenames = contextFilenames(contextOutput)
  const candidates = Array.isArray(data.candidates) ? data.candidates.flatMap((item) => readCandidate(item, filenames)) : []
  return {
    mode: data.decision,
    reason: typeof data.reason === 'string' ? data.reason : '',
    reasonText: typeof data.reason_text === 'string' ? data.reason_text : '',
    hint: asNumber(data.hint),
    threshold: asNumber(data.threshold),
    entities: asTexts(data.entities),
    shortNames: asTexts(data.short_names),
    seedPassages: asNumber(data.seed_passages) ?? 0,
    candidates,
    candidateCount: asNumber(data.candidate_count) ?? candidates.length,
    normalSlots: asNumber(data.normal_slots),
    graphSlotsUsed: asNumber(data.graph_slots_used) ?? 0,
  }
}

export function decisionSummary(view: RetrievalDecisionView): string {
  if (view.mode === 'normal') {
    return `Normal search · ${view.reasonText}`
  }
  const slots = view.graphSlotsUsed === 1 ? '1 graph passage' : `${view.graphSlotsUsed} graph passages`
  return `Graph · ${slots} added · ${view.reasonText}`
}

export function hintText(view: RetrievalDecisionView): string {
  if (view.hint === null) {
    return 'not given, graph check decides'
  }
  const threshold = view.threshold === null ? '' : ` (threshold ${Math.round(view.threshold * 100)}%)`
  return `${Math.round(view.hint * 100)}%${threshold}`
}

export function scoreText(score: number | null): string | null {
  return score === null ? null : `score ${score.toFixed(4)}`
}
