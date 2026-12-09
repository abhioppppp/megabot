import type { DocumentItem, IngestionLogEntry } from '@/features/documents/documentsApi'

export type PipelineStageId = 'validate' | 'parse' | 'route' | 'store' | 'embed'

export type PipelineStageState = 'pending' | 'active' | 'done' | 'failed' | 'skipped'

export interface PipelineStageDefinition {
  id: PipelineStageId
  label: string
  steps: readonly string[]
}

export interface PipelineStage {
  id: PipelineStageId
  label: string
  state: PipelineStageState
  note: string | null
}

export const PIPELINE_STAGES: readonly PipelineStageDefinition[] = [
  { id: 'validate', label: 'Validate', steps: ['validate_file'] },
  { id: 'parse', label: 'Parse', steps: ['parse_document'] },
  { id: 'route', label: 'Profile and route', steps: ['profile_document', 'route_document'] },
  { id: 'store', label: 'Store', steps: ['clear_document_index', 'store_tables'] },
  { id: 'embed', label: 'Embed', steps: ['store_chunks'] },
]

type PipelineDocument = Pick<DocumentItem, 'status' | 'step' | 'error'> & Partial<Pick<DocumentItem, 'store'>>

const TABLES_ONLY_NOTE = 'No text goes to the vector store for this document.'

export function stageIndexOfStep(step: string | null): number {
  if (step === null) {
    return -1
  }
  return PIPELINE_STAGES.findIndex((stage) => stage.steps.includes(step))
}

function latestEntries(log: readonly IngestionLogEntry[]): Map<string, IngestionLogEntry> {
  const latest = new Map<string, IngestionLogEntry>()
  for (const entry of log) {
    latest.set(entry.step, entry)
  }
  return latest
}

function skipNote(definition: PipelineStageDefinition, latest: Map<string, IngestionLogEntry>): string | null {
  const entries = definition.steps.map((step) => latest.get(step))
  const reasons = entries.map((entry) => (typeof entry?.detail.skipped === 'string' ? entry.detail.skipped : null))
  if (reasons.some((reason) => reason === null)) {
    return null
  }
  return reasons.join(' ')
}

function inferredSkip(definition: PipelineStageDefinition, document: PipelineDocument): string | null {
  return definition.id === 'embed' && document.store === 'sql' ? TABLES_ONLY_NOTE : null
}

function stateFor(index: number, document: PipelineDocument): PipelineStageState {
  const current = stageIndexOfStep(document.step)
  switch (document.status) {
    case 'ready':
      return 'done'
    case 'uploaded':
    case 'queued':
      return 'pending'
    case 'processing':
      if (index < current) {
        return 'done'
      }
      return index === Math.max(current, 0) ? 'active' : 'pending'
    case 'failed': {
      const failedAt = Math.max(current, 0)
      if (index < failedAt) {
        return 'done'
      }
      return index === failedAt ? 'failed' : 'pending'
    }
  }
}

export function pipelineStages(document: PipelineDocument, log: readonly IngestionLogEntry[] = []): PipelineStage[] {
  const latest = latestEntries(log)
  return PIPELINE_STAGES.map((definition, index) => {
    const state = stateFor(index, document)
    const logged = log.length > 0 ? skipNote(definition, latest) : inferredSkip(definition, document)
    const skipped = state === 'done' ? logged : null
    return {
      id: definition.id,
      label: definition.label,
      state: skipped === null ? state : 'skipped',
      note: state === 'failed' ? document.error : skipped,
    }
  })
}

export function pipelineSummary(stages: readonly PipelineStage[]): string {
  const failed = stages.find((stage) => stage.state === 'failed')
  if (failed !== undefined) {
    return `Failed at ${failed.label.toLowerCase()}`
  }
  const active = stages.find((stage) => stage.state === 'active')
  if (active !== undefined) {
    return `${active.label}…`
  }
  if (stages.every((stage) => stage.state === 'pending')) {
    return 'Waiting in the queue'
  }
  return 'Ready'
}
