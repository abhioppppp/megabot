import type { StatusTone } from '@/components/kit/Badge'
import type { ModelStatus, ModelTierStatus } from '@/features/settings/settingsApi'

export interface ModelHealth {
  tone: StatusTone
  label: string
  detail: string | null
}

function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`
}

export function formatWait(seconds: number): string {
  const whole = Math.max(1, Math.ceil(seconds))
  if (whole < 60) {
    return plural(whole, 'second')
  }
  return plural(Math.ceil(whole / 60), 'minute')
}

export function modelHealth(status: ModelStatus, failureThreshold: number): ModelHealth {
  switch (status.circuit) {
    case 'unused':
      return { tone: 'neutral', label: 'Not used yet', detail: null }
    case 'open':
      return {
        tone: 'error',
        label: 'Failing',
        detail:
          status.retry_in_seconds === null
            ? 'Skipped until it is tried again.'
            : `Skipped for about ${formatWait(status.retry_in_seconds)}, then tried again.`,
      }
    case 'half_open':
      return { tone: 'warning', label: 'Recovering', detail: 'The next call tests whether it works again.' }
    case 'closed':
      if (status.consecutive_failures === 0) {
        return { tone: 'success', label: 'Healthy', detail: null }
      }
      return {
        tone: 'warning',
        label: plural(status.consecutive_failures, 'recent failure'),
        detail: `It is skipped after ${failureThreshold} failures in a row.`,
      }
  }
}

export function failingCount(tiers: readonly ModelTierStatus[]): number {
  return tiers.reduce((count, tier) => count + tier.models.filter((model) => model.circuit === 'open').length, 0)
}
