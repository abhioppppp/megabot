import { describe, expect, it } from 'vitest'

import { nextQuotaWarning } from '@/features/shell/useQuotaWarnings'
import { quotaWarningLevel, type QuotaResponse } from '@/hooks/useQuota'

const RESETS_AT = '2026-12-09T00:00:00Z'

function quota(remaining: number, limit: number = 50): QuotaResponse {
  return { used: limit - remaining, limit, remaining, resets_at: RESETS_AT }
}

describe('quotaWarningLevel', () => {
  it('stays quiet while more than five requests remain', () => {
    expect(quotaWarningLevel(quota(6))).toBeNull()
  })

  it('warns at five or fewer requests', () => {
    expect(quotaWarningLevel(quota(5))).toBe('low')
    expect(quotaWarningLevel(quota(1))).toBe('low')
  })

  it('reports an exhausted quota, including a zero limit', () => {
    expect(quotaWarningLevel(quota(0))).toBe('exhausted')
    expect(quotaWarningLevel(quota(0, 0))).toBe('exhausted')
  })
})

describe('nextQuotaWarning', () => {
  it('returns a warning keyed by the reset time and level', () => {
    expect(nextQuotaWarning(quota(3), new Set())).toEqual({ key: `${RESETS_AT}:low`, level: 'low' })
  })

  it('does not repeat a warning already shown for this quota window', () => {
    expect(nextQuotaWarning(quota(2), new Set([`${RESETS_AT}:low`]))).toBeNull()
  })

  it('still escalates from low to exhausted in the same window', () => {
    expect(nextQuotaWarning(quota(0), new Set([`${RESETS_AT}:low`]))?.level).toBe('exhausted')
  })

  it('warns again after the quota resets', () => {
    const nextWindow = { ...quota(4), resets_at: '2026-12-10T00:00:00Z' }
    expect(nextQuotaWarning(nextWindow, new Set([`${RESETS_AT}:low`]))?.level).toBe('low')
  })
})
