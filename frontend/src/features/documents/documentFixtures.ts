import type { DocumentItem } from '@/features/documents/documentsApi'

export function documentItem(id: string, overrides: Partial<DocumentItem> = {}): DocumentItem {
  return {
    id,
    filename: `${id}.pdf`,
    mime_type: 'application/pdf',
    size_bytes: 1024,
    version: 1,
    previous_version_id: null,
    status: 'ready',
    step: null,
    error: null,
    detected_type: 'unstructured',
    store: 'vector',
    router_confidence: 0.9,
    route_override: null,
    created_at: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}
