import { useHealth, type CheckStatus } from '@/hooks/useHealth'

type HealthState = CheckStatus | 'loading'

const STATE_TEXT: Record<HealthState, string> = {
  ok: 'ok',
  error: 'error',
  loading: 'checking',
}

const DOT_COLOR: Record<HealthState, string> = {
  ok: 'bg-emerald-500',
  error: 'bg-destructive',
  loading: 'bg-muted-foreground/40',
}

interface HealthDotProps {
  label: string
  state: HealthState
}

function HealthDot({ label, state }: HealthDotProps) {
  return (
    <span className="flex items-center gap-1" title={`${label}: ${STATE_TEXT[state]}`}>
      <span className={`size-1.5 rounded-full ${DOT_COLOR[state]}`} />
      {label}
    </span>
  )
}

export function HealthSummary() {
  const { data, isPending, isError } = useHealth()

  const stateOf = (status: CheckStatus | undefined): HealthState => {
    if (isPending) return 'loading'
    if (isError || status === undefined) return 'error'
    return status
  }

  return (
    <div className="flex items-center gap-3 text-xs text-muted-foreground">
      <HealthDot label="API" state={stateOf(data?.api)} />
      <HealthDot label="DB" state={stateOf(data?.db)} />
      <HealthDot label="Vector" state={stateOf(data?.vector)} />
    </div>
  )
}
