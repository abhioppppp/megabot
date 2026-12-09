import { describe, expect, it } from 'vitest'

import {
  fileExtension,
  MAX_FILES_PER_DROP,
  MAX_UPLOAD_BYTES,
  splitUploads,
  uploadProblem,
} from '@/features/documents/uploadValidation'

describe('uploadProblem', () => {
  it('accepts supported files whatever the extension case', () => {
    expect(uploadProblem({ name: 'Report.PDF', size: 10 })).toBeNull()
    expect(uploadProblem({ name: 'sales.csv', size: MAX_UPLOAD_BYTES })).toBeNull()
  })

  it('rejects unsupported types, empty files and files over the limit', () => {
    expect(uploadProblem({ name: 'setup.exe', size: 10 })).toBe('.exe files are not supported.')
    expect(uploadProblem({ name: 'README', size: 10 })).toBe('Files without an extension are not supported.')
    expect(uploadProblem({ name: 'empty.txt', size: 0 })).toBe('The file is empty.')
    expect(uploadProblem({ name: 'huge.pdf', size: MAX_UPLOAD_BYTES + 1 })).toBe('The file (25 MB) is larger than the 25 MB limit.')
    expect(uploadProblem({ name: 'bigger.pdf', size: 30 * 1024 * 1024 })).toBe('The file (30 MB) is larger than the 25 MB limit.')
  })
})

describe('splitUploads', () => {
  it('keeps valid files in order and explains every rejection', () => {
    const split = splitUploads([
      { name: 'a.pdf', size: 1 },
      { name: 'b.zip', size: 1 },
      { name: 'c.md', size: 1 },
    ])
    expect(split.accepted.map((file) => file.name)).toEqual(['a.pdf', 'c.md'])
    expect(split.rejected).toEqual([{ file: { name: 'b.zip', size: 1 }, reason: '.zip files are not supported.' }])
  })

  it('caps one drop at the batch limit', () => {
    const files = Array.from({ length: MAX_FILES_PER_DROP + 2 }, (_, index) => ({ name: `f${index}.txt`, size: 1 }))
    const split = splitUploads(files)
    expect(split.accepted).toHaveLength(MAX_FILES_PER_DROP)
    expect(split.rejected.map((rejection) => rejection.reason)).toEqual([
      `Upload at most ${MAX_FILES_PER_DROP} files at a time.`,
      `Upload at most ${MAX_FILES_PER_DROP} files at a time.`,
    ])
  })
})

describe('fileExtension', () => {
  it('reads the last extension only', () => {
    expect(fileExtension('archive.tar.CSV')).toBe('csv')
    expect(fileExtension('.hidden')).toBe('')
  })
})
