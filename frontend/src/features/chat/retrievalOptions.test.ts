import { describe, expect, it } from 'vitest'

import { isSearchable, resolveRetrievalOptions, sourceLabel } from '@/features/chat/retrievalOptions'
import type { DocumentItem } from '@/features/documents/documentsApi'

function document(id: string, overrides: Partial<DocumentItem> = {}): DocumentItem {
  return {
    id,
    filename: `${id}.pdf`,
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

describe('resolveRetrievalOptions', () => {
  const available = [document('a'), document('b')]

  it('lets the planner decide in auto mode without a document scope', () => {
    expect(resolveRetrievalOptions('auto', ['a'], available)).toEqual({ mode: 'auto', documentIds: null })
  })

  it('sends manual modes as overrides', () => {
    expect(resolveRetrievalOptions('chat', ['a'], available)).toEqual({ mode: 'chat', documentIds: null })
    expect(resolveRetrievalOptions('tools', ['a'], available)).toEqual({ mode: 'tools', documentIds: null })
  })

  it('searches everything when nothing is selected', () => {
    expect(resolveRetrievalOptions('documents', [], available)).toEqual({ mode: 'documents', documentIds: null })
  })

  it('drops selections that are no longer searchable', () => {
    expect(resolveRetrievalOptions('documents', ['b', 'gone'], available)).toEqual({
      mode: 'documents',
      documentIds: ['b'],
    })
  })

  it('asks the SQL agent in data mode without a document scope', () => {
    expect(resolveRetrievalOptions('data', ['a'], available)).toEqual({ mode: 'data', documentIds: null })
  })
})

describe('isSearchable', () => {
  it('accepts only ready documents in the vector store', () => {
    expect(isSearchable(document('a', { store: 'both' }))).toBe(true)
    expect(isSearchable(document('a', { store: 'sql' }))).toBe(false)
    expect(isSearchable(document('a', { status: 'processing' }))).toBe(false)
  })
})

describe('sourceLabel', () => {
  it('adds the page when there is one', () => {
    expect(sourceLabel({ filename: 'a.pdf', page: 3 })).toBe('a.pdf, page 3')
    expect(sourceLabel({ filename: 'a.md', page: null })).toBe('a.md')
  })
})
