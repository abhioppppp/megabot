import { describe, expect, it } from 'vitest'

import { displayName, shortenMiddle, suggestedPrompts, summarizeLibrary } from '@/features/chat/suggestedPrompts'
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

describe('summarizeLibrary', () => {
  it('counts ready and still-processing files and ignores failed ones', () => {
    const documents = [
      report,
      sales,
      document('queued.pdf', { status: 'queued' }),
      document('uploading.pdf', { status: 'uploaded' }),
      document('running.pdf', { status: 'processing' }),
      document('broken.pdf', { status: 'failed' }),
    ]
    expect(summarizeLibrary(documents)).toEqual({ ready: 2, pending: 3 })
  })

  it('reports an empty library', () => {
    expect(summarizeLibrary([])).toEqual({ ready: 0, pending: 0 })
  })
})

describe('suggestedPrompts', () => {
  it('suggests nothing when no file is ready', () => {
    expect(suggestedPrompts([])).toEqual([])
    expect(suggestedPrompts([document('pending.pdf', { status: 'processing' })])).toEqual([])
    expect(suggestedPrompts([document('broken.pdf', { status: 'failed' })])).toEqual([])
  })

  it('asks about the newest document first, then a second document', () => {
    const older = document('old-notes.pdf', { created_at: '2025-01-01T00:00:00Z' })
    expect(suggestedPrompts([older, report]).map((prompt) => prompt.prompt)).toEqual([
      'Summarize report in five bullet points.',
      'What are the main topics in old-notes?',
      'What are the main topics in report?',
    ])
  })

  it('asks only table questions about a table', () => {
    expect(suggestedPrompts([sales]).map((prompt) => prompt.prompt)).toEqual([
      'How many rows are in sales, and what columns does it have?',
      'Show the first 5 rows of sales.',
    ])
  })

  it('mixes one document and one table question, capped at three', () => {
    expect(suggestedPrompts([report, sales]).map((prompt) => prompt.prompt)).toEqual([
      'Summarize report in five bullet points.',
      'How many rows are in sales, and what columns does it have?',
      'Show the first 5 rows of sales.',
    ])
  })

  it('treats a hybrid file as both a document and a table', () => {
    const prompts = suggestedPrompts([document('budget.xlsx', { store: 'both' })]).map((prompt) => prompt.prompt)
    expect(prompts).toContain('Summarize budget in five bullet points.')
    expect(prompts).toContain('How many rows are in budget, and what columns does it have?')
  })

  it('ignores files stored nowhere and never repeats a question', () => {
    const duplicate = document('report.txt', { created_at: '2025-06-01T00:00:00Z' })
    const unrouted = document('image.pdf', { store: 'none' })
    const prompts = suggestedPrompts([report, duplicate, unrouted]).map((prompt) => prompt.prompt)
    expect(new Set(prompts).size).toBe(prompts.length)
    expect(prompts.some((prompt) => prompt.includes('image'))).toBe(false)
  })

  it('shortens a very long name in the label but keeps it whole in the question', () => {
    const longName = `quarterly_operations_review_${'x'.repeat(120)}_final`
    const [first] = suggestedPrompts([document(`${longName}.pdf`)])
    expect(first?.prompt).toBe(`Summarize ${longName} in five bullet points.`)
    expect(first?.label).toContain('…')
    expect(first?.label.length).toBeLessThan(90)
  })
})

describe('shortenMiddle', () => {
  it('keeps short text and trims long text to the limit', () => {
    expect(shortenMiddle('sales', 10)).toBe('sales')
    const shortened = shortenMiddle('abcdefghijklmnopqrstuvwxyz', 10)
    expect(shortened).toHaveLength(10)
    expect(shortened.startsWith('abcde')).toBe(true)
    expect(shortened.endsWith('wxyz')).toBe(true)
  })
})

describe('displayName', () => {
  it('drops the extension only', () => {
    expect(displayName('q3.report.pdf')).toBe('q3.report')
    expect(displayName('.env')).toBe('.env')
    expect(displayName('README')).toBe('README')
  })
})
