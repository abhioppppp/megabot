import { describe, expect, it } from 'vitest'

import { documentKind } from '@/features/documents/documentKind'

describe('documentKind', () => {
  it('maps the store to prose, table or hybrid', () => {
    expect(documentKind({ store: 'vector', detected_type: 'unknown' })).toBe('prose')
    expect(documentKind({ store: 'sql', detected_type: 'unknown' })).toBe('table')
    expect(documentKind({ store: 'both', detected_type: 'unknown' })).toBe('hybrid')
  })

  it('falls back to the detected type before indexing', () => {
    expect(documentKind({ store: 'none', detected_type: 'structured' })).toBe('table')
    expect(documentKind({ store: 'none', detected_type: 'unknown' })).toBeNull()
  })
})
