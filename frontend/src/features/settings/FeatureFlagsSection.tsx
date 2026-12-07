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
    return (
      <span
        className={
          value
            ? 'rounded-full border border-emerald-400/40 bg-emerald-400/10 px-2 py-0.5 text-xs font-medium text-emerald-300'
            : 'rounded-full border border-border bg-muted/40 px-2 py-0.5 text-xs font-medium text-muted-foreground'
        }
      >
        {value ? 'On' : 'Off'}
      </span>
    )
  }
  return <span className="rounded-md bg-muted/40 px-2 py-0.5 font-mono text-xs text-foreground">{String(value)}</span>
}

function FlagRow({ flag }: { flag: FeatureFlag }) {
  return (
    <li className="flex items-start justify-between gap-4 py-2">
      <div className="grid gap-0.5">
        <span className="font-mono text-xs text-foreground">{flag.name}</span>
        <span className="text-xs text-muted-foreground">{flag.description}</span>
      </div>
      <FlagValue value={flag.value} />
    </li>
  )
}

export function FeatureFlagsSection() {
  const { data, isPending, isError } = useFeatureFlags()
  if (isPending) {
    return <p className="text-sm text-muted-foreground">Loading feature flags…</p>
  }
  if (isError) {
    return <p className="text-sm text-destructive">Could not load the feature flags.</p>
  }
  return (
    <div className="grid gap-3">
      {GROUP_ORDER.map((group) => {
        const flags = data.flags.filter((flag) => flag.group === group)
        if (flags.length === 0) {
          return null
        }
        return (
          <div key={group} className="glass rounded-xl px-4 py-2">
            <h3 className="pt-1 text-xs font-semibold text-muted-foreground">{GROUP_LABELS[group]}</h3>
            <ul aria-label={`${GROUP_LABELS[group]} flags`} className="divide-y divide-border/60">
              {flags.map((flag) => (
                <FlagRow key={flag.name} flag={flag} />
              ))}
            </ul>
          </div>
        )
      })}
    </div>
  )
}
