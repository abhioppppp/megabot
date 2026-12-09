import { describe, expect, it } from 'vitest'

import { documentItem } from '@/features/documents/documentFixtures'
import {
  DEFAULT_FILTERS,
  filterDocuments,
  hasActiveFilters,
  nextSort,
  sortDocuments,
  statusGroup,
} from '@/features/documents/documentsTableModel'

const report = documentItem('report', { filename: 'Report 10.pdf', size_bytes: 500, created_at: '2026-12-03T00:00:00Z' })
const sales = documentItem('sales', {
  filename: 'sales.csv',
  store: 'sql',
  detected_type: 'structured',
  size_bytes: 2000,
  created_at: '2026-12-01T00:00:00Z',
})
const budget = documentItem('budget', {
  filename: 'Report 9.xlsx',
  store: 'both',
  detected_type: 'hybrid',
  status: 'processing',
  step: 'parse_document',
  size_bytes: 1000,
  created_at: '2026-12-02T00:00:00Z',
})
const broken = documentItem('broken', { filename: 'broken.pdf', status: 'failed', store: 'none', detected_type: 'unknown' })
const all = [report, sales, budget, broken]

function ids(documents: { id: string }[]): string[] {
  return documents.map((document) => document.id)
}

describe('filterDocuments', () => {
  it('searches file names without caring about case', () => {
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, query: '  REPORT ' }))).toEqual(['report', 'budget'])
  })

  it('filters by store kind, with hybrid files only under hybrid', () => {
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, store: 'prose' }))).toEqual(['report'])
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, store: 'table' }))).toEqual(['sales'])
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, store: 'hybrid' }))).toEqual(['budget'])
  })

  it('filters by status group and combines filters', () => {
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, status: 'working' }))).toEqual(['budget'])
    expect(ids(filterDocuments(all, { ...DEFAULT_FILTERS, status: 'failed' }))).toEqual(['broken'])
    expect(ids(filterDocuments(all, { query: 'report', store: 'prose', status: 'ready' }))).toEqual(['report'])
  })

  it('groups statuses', () => {
    expect([statusGroup('uploaded'), statusGroup('queued'), statusGroup('ready'), statusGroup('failed')]).toEqual([
      'working',
      'working',
      'ready',
      'failed',
    ])
  })
})

describe('sortDocuments', () => {
  it('sorts names naturally', () => {
    expect(ids(sortDocuments([report, budget], { key: 'name', direction: 'asc' }))).toEqual(['budget', 'report'])
  })

  it('sorts by size, upload date, status and store in both directions', () => {
    expect(ids(sortDocuments([report, sales, budget], { key: 'size', direction: 'desc' }))).toEqual(['sales', 'budget', 'report'])
    expect(ids(sortDocuments([report, sales, budget], { key: 'uploaded', direction: 'asc' }))).toEqual(['sales', 'budget', 'report'])
    expect(ids(sortDocuments(all, { key: 'status', direction: 'asc' }))).toEqual(['broken', 'budget', 'report', 'sales'])
    expect(ids(sortDocuments(all, { key: 'kind', direction: 'asc' }))).toEqual(['report', 'sales', 'budget', 'broken'])
  })

  it('does not change the input array', () => {
    const input = [sales, report]
    sortDocuments(input, { key: 'name', direction: 'asc' })
    expect(ids(input)).toEqual(['sales', 'report'])
  })
})

describe('nextSort', () => {
  it('flips the direction on the same column and picks a sensible start on a new one', () => {
    expect(nextSort({ key: 'name', direction: 'asc' }, 'name')).toEqual({ key: 'name', direction: 'desc' })
    expect(nextSort({ key: 'name', direction: 'asc' }, 'size')).toEqual({ key: 'size', direction: 'desc' })
    expect(nextSort({ key: 'size', direction: 'desc' }, 'status')).toEqual({ key: 'status', direction: 'asc' })
  })
})

describe('hasActiveFilters', () => {
  it('ignores a blank search', () => {
    expect(hasActiveFilters({ ...DEFAULT_FILTERS, query: '   ' })).toBe(false)
    expect(hasActiveFilters({ ...DEFAULT_FILTERS, status: 'failed' })).toBe(true)
  })
})
