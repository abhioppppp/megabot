import { useEffect } from 'react'
import { toast } from 'sonner'

import { quotaWarningLevel, useQuota, type QuotaResponse, type QuotaWarningLevel } from '@/hooks/useQuota'

const SEEN_STORAGE_KEY = 'megabot-quota-warnings'

export interface QuotaWarning {
  key: string
  level: QuotaWarningLevel
}

export function nextQuotaWarning(quota: QuotaResponse, seen: ReadonlySet<string>): QuotaWarning | null {
  const level = quotaWarningLevel(quota)
  if (level === null) {
    return null
  }
  const key = `${quota.resets_at}:${level}`
  return seen.has(key) ? null : { key, level }
}

function readSeen(): Set<string> {
  try {
    const stored: unknown = JSON.parse(sessionStorage.getItem(SEEN_STORAGE_KEY) ?? '[]')
    return new Set(Array.isArray(stored) ? stored.filter((item): item is string => typeof item === 'string') : [])
  } catch {
    return new Set()
  }
}

function markSeen(key: string) {
  const seen = readSeen()
  seen.add(key)
  try {
    sessionStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify([...seen]))
  } catch {
    return
  }
}

function resetTime(resetsAt: string): string {
  const date = new Date(resetsAt)
  return Number.isNaN(date.getTime()) ? resetsAt : date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function showWarning(level: QuotaWarningLevel, quota: QuotaResponse) {
  const resets = resetTime(quota.resets_at)
  if (level === 'exhausted') {
    toast.error('Daily model quota used up', {
      description: `It resets at ${resets}. Until then only repeated questions can be answered, from the cache.`,
      duration: 10_000,
    })
    return
  }
  const noun = quota.remaining === 1 ? 'request' : 'requests'
  toast.warning(`${quota.remaining} model ${noun} left today`, {
    description: `The quota resets at ${resets}. A question can use more than one request.`,
    duration: 8_000,
  })
}

export function useQuotaWarnings() {
  const { data: quota } = useQuota()
  useEffect(() => {
    if (quota === undefined) {
      return
    }
    const warning = nextQuotaWarning(quota, readSeen())
    if (warning !== null) {
      markSeen(warning.key)
      showWarning(warning.level, quota)
    }
  }, [quota])
}
