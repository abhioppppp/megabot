import type { QuotaResponse } from '@/hooks/useQuota'

const MINUTE_MS = 60_000
const HOUR_MINUTES = 60

export function usedPercent(quota: Pick<QuotaResponse, 'used' | 'limit'>): number {
  if (quota.limit <= 0) {
    return 100
  }
  return Math.min(100, Math.round((quota.used / quota.limit) * 100))
}

export function timeUntil(target: string, now: number): string {
  const remainingMs = new Date(target).getTime() - now
  if (Number.isNaN(remainingMs) || remainingMs <= 0) {
    return 'any moment now'
  }
  const minutes = Math.ceil(remainingMs / MINUTE_MS)
  if (minutes < 2) {
    return 'in about a minute'
  }
  if (minutes < HOUR_MINUTES) {
    return `in ${minutes} min`
  }
  const hours = Math.floor(minutes / HOUR_MINUTES)
  const rest = minutes % HOUR_MINUTES
  return rest === 0 ? `in ${hours} h` : `in ${hours} h ${rest} min`
}

export function clockTime(value: string | number, withSeconds = false): string {
  return new Date(value).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    ...(withSeconds ? { second: '2-digit' } : {}),
  })
}
