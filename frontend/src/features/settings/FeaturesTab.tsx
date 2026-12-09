import { StatusBadge } from '@/components/kit/Badge'
import { SkeletonList } from '@/components/kit/Skeleton'
import { ErrorState } from '@/components/kit/States'
import { Surface, SurfaceHeader, SurfaceTitle } from '@/components/kit/Surface'
import { useFeatureFlags, type FeatureFlag, type FlagGroup } from '@/features/settings/settingsApi'

const GROUP_LABELS: Record<FlagGroup, string> = {
  quality: 'Answer quality',
  safety: 'Safety',
  memory: 'Memory',
  retrieval: 'Retrieval',
  ingestion: 'Ingestion',
  tools: 'Tools',
}

const GROUP_ORDER: readonly FlagGroup[] = ['quality', 'safety', 'memory', 'retrieval', 'ingestion', 'tools']

function FlagValue({ value }: { value: FeatureFlag['value'] }) {
  if (typeof value === 'boolean') {
    return value ? <StatusBadge tone="success">On</StatusBadge> : <StatusBadge tone="neutral">Off</StatusBadge>
  }
  return <span className="rounded-md border border-glass-border bg-white/5 px-2 py-0.5 font-mono text-2xs text-foreground">{String(value)}</span>
}

function FlagRow({ flag }: { flag: FeatureFlag }) {
  return (
    <li className="flex items-start justify-between gap-4 py-2.5">
      <div className="grid min-w-0 gap-0.5">
        <span className="font-mono text-xs break-all text-foreground">{flag.name}</span>
        <span className="text-xs text-muted-foreground">{flag.description}</span>
      </div>
      <FlagValue value={flag.value} />
    </li>
  )
}

function switchedOn(flags: readonly FeatureFlag[]): string {
  const switches = flags.filter((flag) => typeof flag.value === 'boolean')
  const on = switches.filter((flag) => flag.value === true).length
  return switches.length === 0 ? `${flags.length} settings` : `${on} of ${switches.length} on`
}

function FlagGroupCard({ group, flags }: { group: FlagGroup; flags: FeatureFlag[] }) {
  return (
    <Surface padding="none" className="px-4 py-3">
      <SurfaceHeader>
        <SurfaceTitle>{GROUP_LABELS[group]}</SurfaceTitle>
        <span className="text-2xs text-muted-foreground">{switchedOn(flags)}</span>
      </SurfaceHeader>
      <ul aria-label={`${GROUP_LABELS[group]} flags`} className="mt-1 divide-y divide-border/60">
        {flags.map((flag) => (
          <FlagRow key={flag.name} flag={flag} />
        ))}
      </ul>
    </Surface>
  )
}

export function FeaturesTab() {
  const { data, isPending, isError, refetch, isRefetching } = useFeatureFlags()
  if (isPending) {
    return <SkeletonList rows={6} />
  }
  if (isError) {
    return (
      <ErrorState
        title="Could not load the feature flags"
        message="The server did not return its settings."
        onRetry={() => void refetch()}
        retrying={isRefetching}
      />
    )
  }
  return (
    <div className="grid gap-4">
      <p className="text-xs text-muted-foreground">
        Read-only. Change a flag in the server's .env file and restart the API. Optional model steps stay off by default to
        save quota.
      </p>
      {GROUP_ORDER.map((group) => {
        const flags = data.flags.filter((flag) => flag.group === group)
        return flags.length === 0 ? null : <FlagGroupCard key={group} group={group} flags={flags} />
      })}
    </div>
  )
}
