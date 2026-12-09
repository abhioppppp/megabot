import { useQuery } from '@tanstack/react-query'

import { getJson } from '@/lib/api'

export interface QuotaResponse {
  used: number
  limit: number
  remaining: number
  resets_at: string
}

const QUOTA_REFRESH_INTERVAL_MS = 30_000
export const LOW_QUOTA_THRESHOLD = 5

export type QuotaWarningLevel = 'low' | 'exhausted'

export function quotaWarningLevel(quota: Pick<QuotaResponse, 'remaining' | 'limit'>): QuotaWarningLevel | null {
  if (quota.limit <= 0 || quota.remaining <= 0) {
    return 'exhausted'
  }
  return quota.remaining <= LOW_QUOTA_THRESHOLD ? 'low' : null
}

export function useQuota() {
  return useQuery({
    queryKey: ['quota'],
    queryFn: () => getJson<QuotaResponse>('/quota'),
    refetchInterval: QUOTA_REFRESH_INTERVAL_MS,
    retry: false,
  })
}
