import type { DocumentItem, DocumentStatus } from '@/features/documents/documentsApi'
import { documentKind, type DocumentKind } from '@/features/documents/documentKind'

export type StoreFilter = 'all' | DocumentKind
export type StatusFilter = 'all' | 'ready' | 'working' | 'failed'
export type SortKey = 'name' | 'kind' | 'status' | 'size' | 'uploaded'
export type SortDirection = 'asc' | 'desc'

export interface DocumentFilters {
  query: string
  store: StoreFilter
  status: StatusFilter
}

export interface DocumentSort {
  key: SortKey
  direction: SortDirection
}

export const DEFAULT_FILTERS: DocumentFilters = { query: '', store: 'all', status: 'all' }
export const DEFAULT_SORT: DocumentSort = { key: 'uploaded', direction: 'desc' }

const WORKING_STATUSES: ReadonlySet<DocumentStatus> = new Set(['uploaded', 'queued', 'processing'])

const STATUS_ORDER: Record<DocumentStatus, number> = {
  failed: 0,
  processing: 1,
  queued: 2,
  uploaded: 3,
  ready: 4,
}

const KIND_ORDER: Record<DocumentKind, number> = { prose: 0, table: 1, hybrid: 2 }
const UNKNOWN_KIND_ORDER = 3

export function statusGroup(status: DocumentStatus): Exclude<StatusFilter, 'all'> {
  if (status === 'ready') {
    return 'ready'
  }
  return WORKING_STATUSES.has(status) ? 'working' : 'failed'
}

function matchesQuery(document: DocumentItem, query: string): boolean {
  const needle = query.trim().toLowerCase()
  return needle === '' || document.filename.toLowerCase().includes(needle)
}

function matchesStore(document: DocumentItem, store: StoreFilter): boolean {
  return store === 'all' || documentKind(document) === store
}

function matchesStatus(document: DocumentItem, status: StatusFilter): boolean {
  return status === 'all' || statusGroup(document.status) === status
}

export function filterDocuments(documents: readonly DocumentItem[], filters: DocumentFilters): DocumentItem[] {
  return documents.filter(
    (document) =>
      matchesQuery(document, filters.query) &&
      matchesStore(document, filters.store) &&
      matchesStatus(document, filters.status),
  )
}

function kindRank(document: DocumentItem): number {
  const kind = documentKind(document)
  return kind === null ? UNKNOWN_KIND_ORDER : KIND_ORDER[kind]
}

const NAME_COLLATOR = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

function compareBy(key: SortKey, left: DocumentItem, right: DocumentItem): number {
  switch (key) {
    case 'name':
      return NAME_COLLATOR.compare(left.filename, right.filename)
    case 'kind':
      return kindRank(left) - kindRank(right)
    case 'status':
      return STATUS_ORDER[left.status] - STATUS_ORDER[right.status]
    case 'size':
      return left.size_bytes - right.size_bytes
    case 'uploaded':
      return left.created_at.localeCompare(right.created_at)
  }
}

export function sortDocuments(documents: readonly DocumentItem[], sort: DocumentSort): DocumentItem[] {
  const sign = sort.direction === 'asc' ? 1 : -1
  return [...documents].sort(
    (left, right) =>
      sign * compareBy(sort.key, left, right) || NAME_COLLATOR.compare(left.filename, right.filename),
  )
}

export function nextSort(current: DocumentSort, key: SortKey): DocumentSort {
  if (current.key !== key) {
    return { key, direction: key === 'uploaded' || key === 'size' ? 'desc' : 'asc' }
  }
  return { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
}

export function isDeletable(document: Pick<DocumentItem, 'status'>): boolean {
  return document.status !== 'processing'
}

export function hasActiveFilters(filters: DocumentFilters): boolean {
  return filters.query.trim() !== '' || filters.store !== 'all' || filters.status !== 'all'
}
