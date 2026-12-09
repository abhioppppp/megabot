import { describe, expect, it } from 'vitest'

import { timeUntil, usedPercent } from '@/features/settings/quotaDisplay'

const NOW = Date.parse('2026-12-08T10:00:00Z')

describe('usedPercent', () => {
  it('caps at 100 and treats a zero limit as full', () => {
    expect(usedPercent({ used: 10, limit: 50 })).toBe(20)
    expect(usedPercent({ used: 70, limit: 50 })).toBe(100)
    expect(usedPercent({ used: 0, limit: 0 })).toBe(100)
  })
})

describe('timeUntil', () => {
  it('describes the wait in minutes and hours', () => {
    expect(timeUntil('2026-12-08T09:59:00Z', NOW)).toBe('any moment now')
    expect(timeUntil('2026-12-08T10:00:30Z', NOW)).toBe('in about a minute')
    expect(timeUntil('2026-12-08T10:45:00Z', NOW)).toBe('in 45 min')
    expect(timeUntil('2026-12-08T13:00:00Z', NOW)).toBe('in 3 h')
    expect(timeUntil('2026-12-08T13:20:00Z', NOW)).toBe('in 3 h 20 min')
    expect(timeUntil('not a date', NOW)).toBe('any moment now')
  })
})
