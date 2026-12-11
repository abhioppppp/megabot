import { describe, expect, it } from 'vitest'

import { documentsButtonDescription, summarizeDocuments } from '@/components/layout/sidebarDocumentsSummary'

describe('sidebar documents summary', () => {
  it('counts every document and the ones still being processed', () => {
    const summary = summarizeDocuments([
      { status: 'ready' },
      { status: 'queued' },
      { status: 'processing' },
      { status: 'failed' },
      { status: 'uploaded' },
    ])
    expect(summary).toEqual({ total: 5, inProgress: 3 })
  })

  it('describes the file count and any processing work for screen readers', () => {
    expect(documentsButtonDescription({ total: 1, inProgress: 0 })).toBe('1 file')
    expect(documentsButtonDescription({ total: 8, inProgress: 2 })).toBe('8 files, 2 processing')
  })
})
