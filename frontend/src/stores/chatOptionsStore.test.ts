import { describe, expect, it } from 'vitest'

import { migrateChatOptions } from '@/stores/chatOptionsStore'

describe('migrateChatOptions', () => {
  it('turns the old documents toggle into a mode', () => {
    expect(migrateChatOptions({ useDocuments: true, scopedDocumentIds: ['a'] }, 0)).toEqual({
      mode: 'documents',
      scopedDocumentIds: ['a'],
    })
    expect(migrateChatOptions({ useDocuments: false }, 0)).toEqual({ mode: 'auto', scopedDocumentIds: [] })
  })

  it('moves the old chat default to auto but keeps other manual modes', () => {
    expect(migrateChatOptions({ mode: 'chat' }, 1)).toEqual({ mode: 'auto', scopedDocumentIds: [] })
    expect(migrateChatOptions({ mode: 'data', scopedDocumentIds: ['a', 3] }, 1)).toEqual({
      mode: 'data',
      scopedDocumentIds: ['a'],
    })
  })

  it('keeps any valid mode chosen after auto existed and drops junk', () => {
    expect(migrateChatOptions({ mode: 'chat' }, 2)).toEqual({ mode: 'chat', scopedDocumentIds: [] })
    expect(migrateChatOptions({ mode: 'tools' }, 2)).toEqual({ mode: 'tools', scopedDocumentIds: [] })
    expect(migrateChatOptions(null, 2)).toEqual({ mode: 'auto', scopedDocumentIds: [] })
    expect(migrateChatOptions({ mode: 'sql' }, 2)).toEqual({ mode: 'auto', scopedDocumentIds: [] })
  })
})
