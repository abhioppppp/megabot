import { useQuery } from '@tanstack/react-query'

import { getJson } from '@/lib/api'

export type IntegrationState = 'connected' | 'failed' | 'disabled'

export interface IntegrationStatus {
  name: string
  label: string
  state: IntegrationState
  detail: string | null
  tools: string[]
  account: string | null
}

export interface IntegrationsResponse {
  tools: string[]
  integrations: IntegrationStatus[]
}

export function useIntegrations() {
  return useQuery({
    queryKey: ['integrations'],
    queryFn: () => getJson<IntegrationsResponse>('/integrations'),
    retry: false,
  })
}

export type FlagGroup = 'quality' | 'safety' | 'memory' | 'retrieval' | 'ingestion' | 'tools'

export interface FeatureFlag {
  name: string
  value: boolean | number | string
  group: FlagGroup
  description: string
}

export interface FeatureFlagsResponse {
  flags: FeatureFlag[]
}

export function useFeatureFlags() {
  return useQuery({
    queryKey: ['feature-flags'],
    queryFn: () => getJson<FeatureFlagsResponse>('/settings/flags'),
    retry: false,
  })
}
