import { Cpu } from 'lucide-react'

import { StatusBadge } from '@/components/kit/Badge'
import { SkeletonList } from '@/components/kit/Skeleton'
import { ErrorState } from '@/components/kit/States'
import { Surface, SurfaceDescription, SurfaceHeader, SurfaceTitle } from '@/components/kit/Surface'
import { failingCount, modelHealth } from '@/features/settings/modelHealth'
import { useModels, type ModelStatus, type ModelTier, type ModelTierStatus, type ModelsResponse } from '@/features/settings/settingsApi'

const TIER_DESCRIPTIONS: Record<ModelTier, string> = {
  router: 'Plans each turn: guard, rewrite and route in one structured call.',
  answer: 'Writes the final answer for chat, documents, data and tool routes.',
  embedding: 'Turns document chunks and questions into vectors for search.',
}

function ModelRow({ status, failureThreshold }: { status: ModelStatus; failureThreshold: number }) {
  const health = modelHealth(status, failureThreshold)
  return (
    <li className="flex items-start gap-3 py-2.5">
      <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border border-glass-border text-2xs text-muted-foreground tabular-nums">
        {status.position}
      </span>
      <div className="grid min-w-0 flex-1 gap-0.5">
        <span className="font-mono text-xs break-all text-foreground">{status.model}</span>
        {health.detail !== null ? <span className="text-xs text-muted-foreground">{health.detail}</span> : null}
      </div>
      <StatusBadge tone={health.tone}>{health.label}</StatusBadge>
    </li>
  )
}

function TierCard({ tier, failureThreshold }: { tier: ModelTierStatus; failureThreshold: number }) {
  return (
    <Surface padding="none" className="px-4 py-3">
      <SurfaceHeader>
        <SurfaceTitle>{tier.label}</SurfaceTitle>
        <span className="text-2xs text-muted-foreground">
          {tier.models.length === 1 ? '1 model' : `${tier.models.length} models, tried in order`}
        </span>
      </SurfaceHeader>
      <SurfaceDescription className="mt-0.5">{TIER_DESCRIPTIONS[tier.tier]}</SurfaceDescription>
      <ol aria-label={`${tier.label} models`} className="mt-1 divide-y divide-border/60">
        {tier.models.map((status) => (
          <ModelRow key={status.model} status={status} failureThreshold={failureThreshold} />
        ))}
      </ol>
    </Surface>
  )
}

function ModelsSummary({ data }: { data: ModelsResponse }) {
  const failing = failingCount(data.tiers)
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      {failing === 0 ? (
        <StatusBadge tone="success">No model is failing</StatusBadge>
      ) : (
        <StatusBadge tone="error">{failing === 1 ? '1 model failing' : `${failing} models failing`}</StatusBadge>
      )}
      <span>
        A model is skipped after {data.failure_threshold} failures in a row, then tried again after {data.reset_seconds}{' '}
        seconds. Embeddings use {data.embedding_dim} dimensions.
      </span>
    </div>
  )
}

export function ModelsTab() {
  const { data, isPending, isError, refetch, isRefetching } = useModels()
  if (isPending) {
    return <SkeletonList rows={6} />
  }
  if (isError) {
    return (
      <ErrorState
        title="Could not load the models"
        message="The server did not return the model list."
        onRetry={() => void refetch()}
        retrying={isRefetching}
      />
    )
  }
  return (
    <div className="grid gap-4">
      <ModelsSummary data={data} />
      {data.tiers.map((tier) => (
        <TierCard key={tier.tier} tier={tier} failureThreshold={data.failure_threshold} />
      ))}
      <p className="flex items-start gap-2 text-xs text-muted-foreground">
        <Cpu className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
        Every model is a free OpenRouter model set in the server's .env file. Failure counts live in memory and reset when
        the server restarts. Reading this page makes no model calls.
      </p>
    </div>
  )
}
