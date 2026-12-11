import { AlertCircle, Clock, RotateCcw, X } from 'lucide-react'

import { Button, IconButton } from '@/components/kit/Button'
import { formatResetTime, isRetryable, manualModesFor } from '@/features/chat/chatNoticeRules'
import type { ModeOption } from '@/features/chat/modeOptions'
import type { PlanRoute } from '@/features/trace/planView'
import { cn } from '@/lib/utils'
import type { ChatMode } from '@/stores/chatOptionsStore'
import type { ChatStreamError } from '@/stores/chatStreamStore'

interface ModeOfferProps {
  modes: readonly ModeOption[]
  onSwitchMode: (mode: ChatMode) => void
  lead: string
}

export function ModeOffer({ modes, onSwitchMode, lead }: ModeOfferProps) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs text-muted-foreground">{lead}</span>
      {modes.map((option) => {
        const Icon = option.icon
        return (
          <Button key={option.value} type="button" variant="outline" size="xs" onClick={() => onSwitchMode(option.value)}>
            <Icon className={option.tone} aria-hidden="true" />
            Use {option.name}
          </Button>
        )
      })}
    </div>
  )
}

function QuotaNotice({ resetAt }: { resetAt: string | null }) {
  return (
    <>
      <p className="font-medium">The daily model quota is used up.</p>
      <p className="text-foreground/80">
        {resetAt === null ? 'It resets tomorrow.' : `It resets ${formatResetTime(resetAt)}.`} Until then only questions
        asked before can be answered, from the cache.
      </p>
    </>
  )
}

export interface ChatNoticeProps {
  error: ChatStreamError
  mode: ChatMode
  failedRoute: PlanRoute | null
  onRetry: () => void
  onDismiss: () => void
  onSwitchMode: (mode: ChatMode) => void
}

export function ChatNotice({ error, mode, failedRoute, onRetry, onDismiss, onSwitchMode }: ChatNoticeProps) {
  const quota = error.code === 'quota_exceeded'
  const offerManualMode = error.code === 'rate_limited' && mode === 'auto'
  const Icon = quota ? Clock : AlertCircle
  return (
    <div
      role="alert"
      className={cn(
        'rise-in flex gap-3 rounded-xl border px-4 py-3 text-sm',
        quota ? 'border-warning/40 bg-warning/10 text-warning' : 'border-destructive/30 bg-destructive/5 text-destructive',
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <div className="grid min-w-0 flex-1 gap-2">
        <div>{quota ? <QuotaNotice resetAt={error.resetAt} /> : <p>{error.message}</p>}</div>
        {offerManualMode && (
          <ModeOffer
            modes={manualModesFor(failedRoute)}
            onSwitchMode={onSwitchMode}
            lead="Auto mode spends a request on planning. A fixed mode skips it:"
          />
        )}
        {isRetryable(error.code) && (
          <div>
            <Button type="button" variant="outline" size="xs" onClick={onRetry}>
              <RotateCcw aria-hidden="true" />
              Retry
            </Button>
          </div>
        )}
      </div>
      <IconButton label="Dismiss" icon={<X />} size="sm" className="-mt-1 -mr-2 shrink-0" onClick={onDismiss} />
    </div>
  )
}
