import { Badge } from '@/components/ui/badge'
import { useHealth, type CheckStatus } from '@/hooks/useHealth'

type BadgeState = CheckStatus | 'loading'

interface StatusBadgeProps {
  label: string
  state: BadgeState
}

const STATE_TEXT: Record<BadgeState, string> = {
  ok: 'ok',
  error: 'error',
  loading: 'checking',
}

const STATE_VARIANT: Record<BadgeState, 'default' | 'destructive' | 'outline'> = {
  ok: 'default',
  error: 'destructive',
  loading: 'outline',
}

function StatusBadge({ label, state }: StatusBadgeProps) {
  return (
    <div className="flex items-center justify-between gap-4 rounded-lg border px-4 py-3">
      <span className="text-sm font-medium">{label}</span>
      <Badge variant={STATE_VARIANT[state]}>{STATE_TEXT[state]}</Badge>
    </div>
  )
}

export function HealthBadges() {
  const { data, isPending, isError } = useHealth()

  const stateOf = (status: CheckStatus | undefined): BadgeState => {
    if (isPending) return 'loading'
    if (isError || status === undefined) return 'error'
    return status
  }

  return (
    <div className="grid w-full max-w-md gap-3">
      <StatusBadge label="API" state={stateOf(data?.api)} />
      <StatusBadge label="Database" state={stateOf(data?.db)} />
      <StatusBadge label="Vector extension" state={stateOf(data?.vector)} />
    </div>
  )
}
