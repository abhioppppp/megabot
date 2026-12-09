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

export type ModelTier = 'router' | 'answer' | 'embedding'
export type CircuitStatus = 'unused' | 'closed' | 'open' | 'half_open'

export interface ModelStatus {
  model: string
  position: number
  circuit: CircuitStatus
  consecutive_failures: number
  retry_in_seconds: number | null
}

export interface ModelTierStatus {
  tier: ModelTier
  label: string
  models: ModelStatus[]
}

export interface ModelsResponse {
  tiers: ModelTierStatus[]
  failure_threshold: number
  reset_seconds: number
  embedding_dim: number
}

const MODELS_REFRESH_INTERVAL_MS = 10_000

export function useModels() {
  return useQuery({
    queryKey: ['settings-models'],
    queryFn: () => getJson<ModelsResponse>('/settings/models'),
    refetchInterval: MODELS_REFRESH_INTERVAL_MS,
    retry: false,
  })
}
