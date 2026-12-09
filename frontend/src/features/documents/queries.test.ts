import { describe, expect, it } from 'vitest'

import { documentItem } from '@/features/documents/documentFixtures'
import { restoreFailed } from '@/features/documents/queries'
import { oldestWaiting, resultMessage } from '@/features/documents/useDocumentUploads'
import type { UploadEntry } from '@/stores/uploadStore'

describe('restoreFailed', () => {
  const first = documentItem('a')
  const second = documentItem('b')
  const third = documentItem('c')

  it('puts back only the documents that failed, in their original order', () => {
    expect(restoreFailed([third], [first, second, third], new Set(['a']))?.map((document) => document.id)).toEqual(['a', 'c'])
  })

  it('keeps the current list when there is no snapshot', () => {
    expect(restoreFailed([third], undefined, new Set(['a']))?.map((document) => document.id)).toEqual(['c'])
  })
})

function entry(id: string, sequence: number, phase: UploadEntry['phase']): UploadEntry {
  return {
    id,
    sequence,
    file: new File(['x'], `${id}.txt`),
    filename: `${id}.txt`,
    size: 1,
    phase,
    progress: 0,
    message: null,
    documentId: null,
  }
}

describe('upload queue', () => {
  it('uploads the oldest waiting file first', () => {
    const entries = [entry('late', 5, 'waiting'), entry('busy', 1, 'uploading'), entry('early', 2, 'waiting')]
    expect(oldestWaiting(entries)?.id).toBe('early')
    expect(oldestWaiting([entry('done', 1, 'created')])).toBeUndefined()
  })

  it('explains duplicates and rejections', () => {
    const existing = documentItem('old', { filename: 'old.pdf', version: 2 })
    expect(resultMessage({ filename: 'new.pdf', outcome: 'duplicate', duplicate: true, document: existing, error: null })).toBe(
      'Already uploaded as old.pdf (v2).',
    )
    expect(resultMessage({ filename: 'x.pdf', outcome: 'rejected', duplicate: false, document: null, error: 'Encrypted' })).toBe(
      'Encrypted',
    )
    expect(resultMessage({ filename: 'x.pdf', outcome: 'created', duplicate: false, document: existing, error: null })).toBeNull()
  })
})
