import { useQuery } from '@tanstack/react-query'

import { getJson } from '@/lib/api'

export type CheckStatus = 'ok' | 'error'

export interface HealthResponse {
  api: 'ok'
  db: CheckStatus
  vector: CheckStatus
  fts5: CheckStatus
}

const HEALTH_REFRESH_INTERVAL_MS = 15_000

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => getJson<HealthResponse>('/health'),
    refetchInterval: HEALTH_REFRESH_INTERVAL_MS,
    retry: false,
  })
}
