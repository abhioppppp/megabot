import { deleteJson, getJson, postForm, postFormWithProgress, postJson, type UploadProgressHandler } from '@/lib/api'

export type DocumentStatus = 'uploaded' | 'queued' | 'processing' | 'ready' | 'failed'
export type DetectedType = 'structured' | 'unstructured' | 'hybrid' | 'unknown'
export type DocumentStore = 'sql' | 'vector' | 'both' | 'none'
export type RouteOverride = 'structured' | 'unstructured'
export type RouteOverrideChoice = 'auto' | RouteOverride
export type StepStatus = 'ok' | 'failed' | 'deferred'

export interface DocumentItem {
  id: string
  filename: string
  mime_type: string
  size_bytes: number
  version: number
  previous_version_id: string | null
  status: DocumentStatus
  step: string | null
  error: string | null
  detected_type: DetectedType
  store: DocumentStore
  router_confidence: number | null
  route_override: RouteOverride | null
  created_at: string
}

export interface IngestionLogEntry {
  step: string
  status: StepStatus
  attempt: number | null
  duration_ms: number | null
  requests: number
  at: string | null
  detail: Record<string, unknown>
  error: string | null
}

export interface DatasetColumn {
  name: string
  source_name: string
  type: string
  description: string | null
}

export type SampleValue = string | number | boolean | null

export interface DatasetTable {
  table_name: string
  source_table: string | null
  sheet: string | null
  page: number | null
  row_count: number
  columns: DatasetColumn[]
  sample_rows: SampleValue[][]
}

export interface DocumentDetails {
  document: DocumentItem
  router_reason: string | null
  ingestion_log: IngestionLogEntry[]
  tables: DatasetTable[]
  chunk_count: number
  parent_chunk_count: number
  requests_spent: number
}

export interface UploadResult {
  filename: string
  outcome: 'created' | 'duplicate' | 'rejected'
  duplicate: boolean
  document: DocumentItem | null
  error: string | null
}

interface DocumentListResponse {
  documents: DocumentItem[]
}

interface UploadDocumentsResponse {
  results: UploadResult[]
}

export const ACCEPTED_EXTENSIONS: readonly string[] = ['pdf', 'docx', 'pptx', 'txt', 'md', 'csv', 'xlsx', 'json']

export async function listDocuments(): Promise<DocumentItem[]> {
  return (await getJson<DocumentListResponse>('/documents')).documents
}

export async function uploadDocuments(files: File[]): Promise<UploadResult[]> {
  const form = new FormData()
  for (const file of files) {
    form.append('files', file)
  }
  return (await postForm<UploadDocumentsResponse>('/documents', form)).results
}

export async function uploadDocument(file: File, onProgress: UploadProgressHandler): Promise<UploadResult> {
  const form = new FormData()
  form.append('files', file)
  const response = await postFormWithProgress<UploadDocumentsResponse>('/documents', form, onProgress)
  const result = response.results[0]
  if (result === undefined) {
    throw new Error('The server did not report a result for this file.')
  }
  return result
}

export function deleteDocument(documentId: string): Promise<void> {
  return deleteJson(`/documents/${documentId}`)
}

export interface ReindexRequest {
  documentId: string
  routeOverride?: RouteOverrideChoice
}

export function reindexDocument({ documentId, routeOverride }: ReindexRequest): Promise<DocumentItem> {
  const body = routeOverride === undefined ? {} : { route_override: routeOverride }
  return postJson<DocumentItem>(`/documents/${documentId}/reindex`, body)
}

export function getDocumentDetails(documentId: string): Promise<DocumentDetails> {
  return getJson<DocumentDetails>(`/documents/${documentId}/details`)
}

export interface SourceChunkPreview {
  chunk_id: number
  document_id: string
  filename: string
  page: number | null
  heading_path: string[]
  content: string
}

export interface ChunkPreview {
  document_id: string
  total: number
  chunks: SourceChunkPreview[]
}

export function getChunkPreview(documentId: string, limit: number): Promise<ChunkPreview> {
  return getJson<ChunkPreview>(`/documents/${documentId}/chunks?limit=${limit}`)
}
