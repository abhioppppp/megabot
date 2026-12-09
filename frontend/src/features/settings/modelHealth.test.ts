import { describe, expect, it } from 'vitest'

import { failingCount, formatWait, modelHealth } from '@/features/settings/modelHealth'
import type { ModelStatus } from '@/features/settings/settingsApi'

function status(overrides: Partial<ModelStatus>): ModelStatus {
  return { model: 'm:free', position: 1, circuit: 'closed', consecutive_failures: 0, retry_in_seconds: null, ...overrides }
}

describe('modelHealth', () => {
  it('describes every circuit state', () => {
    expect(modelHealth(status({ circuit: 'unused' }), 3)).toEqual({ tone: 'neutral', label: 'Not used yet', detail: null })
    expect(modelHealth(status({}), 3).label).toBe('Healthy')
    expect(modelHealth(status({ consecutive_failures: 1 }), 3)).toEqual({
      tone: 'warning',
      label: '1 recent failure',
      detail: 'It is skipped after 3 failures in a row.',
    })
    expect(modelHealth(status({ circuit: 'open', consecutive_failures: 3, retry_in_seconds: 41.2 }), 3)).toEqual({
      tone: 'error',
      label: 'Failing',
      detail: 'Skipped for about 42 seconds, then tried again.',
    })
    expect(modelHealth(status({ circuit: 'half_open' }), 3).label).toBe('Recovering')
  })
})

describe('formatWait', () => {
  it('rounds up to seconds, then minutes', () => {
    expect(formatWait(0.2)).toBe('1 second')
    expect(formatWait(59.5)).toBe('1 minute')
    expect(formatWait(125)).toBe('3 minutes')
  })
})

describe('failingCount', () => {
  it('counts open circuits across tiers', () => {
    const tiers = [
      { tier: 'router' as const, label: 'Router', models: [status({ circuit: 'open' }), status({})] },
      { tier: 'answer' as const, label: 'Answers', models: [status({ circuit: 'open' })] },
    ]
    expect(failingCount(tiers)).toBe(2)
  })
})
