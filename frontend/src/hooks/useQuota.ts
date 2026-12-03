import { useQuery } from '@tanstack/react-query'

import { getJson } from '@/lib/api'

export interface QuotaResponse {
  used: number
  limit: number
  remaining: number
  resets_at: string
}

const QUOTA_REFRESH_INTERVAL_MS = 30_000

export function useQuota() {
  return useQuery({
    queryKey: ['quota'],
    queryFn: () => getJson<QuotaResponse>('/quota'),
    refetchInterval: QUOTA_REFRESH_INTERVAL_MS,
    retry: false,
  })
}
