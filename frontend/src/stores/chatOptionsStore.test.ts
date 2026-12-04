import { describe, expect, it } from 'vitest'

import { migrateChatOptions } from '@/stores/chatOptionsStore'

describe('migrateChatOptions', () => {
  it('turns the old documents toggle into a mode', () => {
    expect(migrateChatOptions({ useDocuments: true, scopedDocumentIds: ['a'] })).toEqual({
      mode: 'documents',
      scopedDocumentIds: ['a'],
    })
    expect(migrateChatOptions({ useDocuments: false })).toEqual({ mode: 'chat', scopedDocumentIds: [] })
  })

  it('keeps a valid mode and drops junk', () => {
    expect(migrateChatOptions({ mode: 'data', scopedDocumentIds: ['a', 3] })).toEqual({
      mode: 'data',
      scopedDocumentIds: ['a'],
    })
    expect(migrateChatOptions(null)).toEqual({ mode: 'chat', scopedDocumentIds: [] })
    expect(migrateChatOptions({ mode: 'sql' })).toEqual({ mode: 'chat', scopedDocumentIds: [] })
  })
})
