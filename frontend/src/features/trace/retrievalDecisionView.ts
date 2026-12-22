export type RetrievalMode = 'normal' | 'graph'

export interface GraphCandidateView {
  chunkId: number
  hop: number
  path: string[]
  linksFoundChunk: boolean
  fusedRank: number | null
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
  hubs: string[]
  candidates: GraphCandidateView[]
  candidateCount: number
  normalSlots: number | null
  graphSlotsUsed: number
  graphSlotsReturned: number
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
      linksFoundChunk: record.links_found_chunk === true,
      fusedRank: asNumber(record.fused_rank),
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
    hubs: asTexts(data.hubs),
    candidates,
    candidateCount: asNumber(data.candidate_count) ?? candidates.length,
    normalSlots: asNumber(data.normal_slots),
    graphSlotsUsed: asNumber(data.graph_slots_used) ?? 0,
    graphSlotsReturned: asNumber(data.graph_slots_returned) ?? 0,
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
