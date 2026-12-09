import { describe, expect, it } from 'vitest'

import { displayName, libraryKind, suggestedPrompts } from '@/features/chat/suggestedPrompts'
import type { DocumentItem } from '@/features/documents/documentsApi'

function document(filename: string, overrides: Partial<DocumentItem> = {}): DocumentItem {
  return {
    id: filename,
    filename,
    mime_type: 'application/pdf',
    size_bytes: 1,
    version: 1,
    previous_version_id: null,
    status: 'ready',
    step: null,
    error: null,
    detected_type: 'unstructured',
    store: 'vector',
    router_confidence: 0.9,
    route_override: null,
    created_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

const report = document('report.pdf')
const sales = document('sales.csv', { store: 'sql', detected_type: 'structured', created_at: '2026-02-01T00:00:00Z' })

describe('libraryKind', () => {
  it.each([
    [[], 'empty'],
    [[report], 'documents'],
    [[sales], 'tables'],
    [[report, sales], 'both'],
    [[document('mixed.xlsx', { store: 'both' })], 'both'],
    [[document('pending.pdf', { status: 'processing' })], 'empty'],
  ] as const)('classifies a library', (documents, kind) => {
    expect(libraryKind(documents)).toBe(kind)
  })
})

describe('suggestedPrompts', () => {
  it('offers four general prompts when nothing is uploaded', () => {
    const prompts = suggestedPrompts([])
    expect(prompts).toHaveLength(4)
    expect(prompts.some((prompt) => prompt.tone === 'documents' || prompt.tone === 'data')).toBe(false)
  })

  it('names the newest document for prose uploads', () => {
    const older = document('old-notes.pdf', { created_at: '2025-01-01T00:00:00Z' })
    const prompts = suggestedPrompts([older, report])
    expect(prompts).toHaveLength(4)
    expect(prompts[0]?.prompt).toBe('Summarize report in five bullet points.')
    expect(prompts.every((prompt) => prompt.tone === 'documents')).toBe(true)
  })

  it('names the table for tabular uploads', () => {
    const prompts = suggestedPrompts([sales])
    expect(prompts).toHaveLength(4)
    expect(prompts[0]?.label).toBe('Describe sales')
  })

  it('mixes document and table prompts when both exist', () => {
    const prompts = suggestedPrompts([report, sales])
    expect(prompts).toHaveLength(4)
    expect(prompts.map((prompt) => prompt.tone)).toContain('data')
    expect(prompts.some((prompt) => prompt.prompt.includes('report') && prompt.prompt.includes('sales'))).toBe(true)
  })

  it('treats a hybrid file as both a document and a table', () => {
    const prompts = suggestedPrompts([document('budget.xlsx', { store: 'both' })])
    expect(prompts.some((prompt) => prompt.prompt === 'Do the numbers in budget back up what its text says?')).toBe(true)
  })
})

describe('displayName', () => {
  it('drops the extension only', () => {
    expect(displayName('q3.report.pdf')).toBe('q3.report')
    expect(displayName('.env')).toBe('.env')
    expect(displayName('README')).toBe('README')
  })
})
