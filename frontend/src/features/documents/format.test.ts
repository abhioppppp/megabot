import { describe, expect, it } from 'vitest'

import { formatConfidence } from '@/features/documents/format'

describe('formatConfidence', () => {
  it('shows a rounded percentage', () => {
    expect(formatConfidence(0.954)).toBe('95%')
    expect(formatConfidence(1)).toBe('100%')
  })

  it('shows nothing when the router has not run', () => {
    expect(formatConfidence(null)).toBe('')
  })
})
