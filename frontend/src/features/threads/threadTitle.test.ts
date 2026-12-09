import { describe, expect, it } from 'vitest'

import { cleanTitle, MAX_THREAD_TITLE_LENGTH } from '@/features/threads/threadTitle'

describe('cleanTitle', () => {
  it('collapses whitespace and trims the ends', () => {
    expect(cleanTitle('  Quarterly \n  sales\treview ')).toBe('Quarterly sales review')
  })

  it('returns an empty string for blank input', () => {
    expect(cleanTitle(' \n\t ')).toBe('')
  })

  it('caps the length at the backend limit', () => {
    expect(cleanTitle('x'.repeat(MAX_THREAD_TITLE_LENGTH + 20))).toHaveLength(MAX_THREAD_TITLE_LENGTH)
  })
})
