import { describe, expect, it } from 'vitest'

import type { IngestionLogEntry } from '@/features/documents/documentsApi'
import { pipelineStages, pipelineSummary, stageIndexOfStep } from '@/features/documents/pipeline'

function states(document: Parameters<typeof pipelineStages>[0], log: IngestionLogEntry[] = []) {
  return pipelineStages(document, log).map((stage) => stage.state)
}

function logEntry(step: string, detail: Record<string, unknown> = {}): IngestionLogEntry {
  return { step, status: 'ok', attempt: 1, duration_ms: 5, requests: 0, at: null, detail, error: null }
}

describe('stageIndexOfStep', () => {
  it('maps every backend step onto one of the five stages', () => {
    expect(
      [
        'validate_file',
        'parse_document',
        'profile_document',
        'route_document',
        'clear_document_index',
        'store_tables',
        'store_chunks',
      ].map(stageIndexOfStep),
    ).toEqual([0, 1, 2, 2, 3, 3, 4])
    expect(stageIndexOfStep(null)).toBe(-1)
    expect(stageIndexOfStep('unknown_step')).toBe(-1)
  })
})

describe('pipelineStages', () => {
  it('waits while queued', () => {
    expect(states({ status: 'queued', step: null, error: null })).toEqual(['pending', 'pending', 'pending', 'pending', 'pending'])
    expect(pipelineSummary(pipelineStages({ status: 'queued', step: null, error: null }))).toBe('Waiting in the queue')
  })

  it('marks earlier stages done and the current one active while processing', () => {
    const document = { status: 'processing' as const, step: 'route_document', error: null }
    expect(states(document)).toEqual(['done', 'done', 'active', 'pending', 'pending'])
    expect(pipelineSummary(pipelineStages(document))).toBe('Profile and route…')
  })

  it('starts at validate when a job has been claimed but has no step yet', () => {
    expect(states({ status: 'processing', step: null, error: null })).toEqual(['active', 'pending', 'pending', 'pending', 'pending'])
  })

  it('stops at the failed stage and carries the error', () => {
    const document = { status: 'failed' as const, step: 'parse_document', error: 'parse_document: encrypted PDF' }
    const stages = pipelineStages(document)
    expect(stages.map((stage) => stage.state)).toEqual(['done', 'failed', 'pending', 'pending', 'pending'])
    expect(stages[1]?.note).toBe('parse_document: encrypted PDF')
    expect(pipelineSummary(stages)).toBe('Failed at parse')
  })

  it('finishes every stage when ready, marking stages the log says were skipped', () => {
    const log = [logEntry('store_chunks', { skipped: 'No text to index.' }), logEntry('store_tables')]
    const stages = pipelineStages({ status: 'ready', step: 'store_chunks', error: null }, log)
    expect(stages.map((stage) => stage.state)).toEqual(['done', 'done', 'done', 'done', 'skipped'])
    expect(stages[4]?.note).toBe('No text to index.')
    expect(pipelineSummary(stages)).toBe('Ready')
  })

  it('uses the latest attempt of a step from the log', () => {
    const log = [logEntry('store_chunks', { skipped: 'old' }), logEntry('store_chunks')]
    expect(states({ status: 'ready', step: null, error: null }, log).at(-1)).toBe('done')
  })

  it('infers a skipped embed step for a tables-only file when there is no log', () => {
    const stages = pipelineStages({ status: 'ready', step: null, error: null, store: 'sql' })
    expect(stages.map((stage) => stage.state)).toEqual(['done', 'done', 'done', 'done', 'skipped'])
    expect(pipelineStages({ status: 'ready', step: null, error: null, store: 'both' }).at(-1)?.state).toBe('done')
  })
})
