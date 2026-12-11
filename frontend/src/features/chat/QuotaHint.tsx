import { Clock, Gauge } from 'lucide-react'

import { ModeOffer } from '@/features/chat/ChatNotice'
import { formatResetTime, manualModesFor } from '@/features/chat/chatNoticeRules'
import { quotaWarningLevel, useQuota } from '@/hooks/useQuota'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'

export function QuotaHint() {
  const { data: quota } = useQuota()
  const mode = useChatOptionsStore((state) => state.mode)
  const setMode = useChatOptionsStore((state) => state.setMode)
  if (quota === undefined) {
    return null
  }
  const level = quotaWarningLevel(quota)
  if (level === 'exhausted') {
    return (
      <p role="status" className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2 text-xs text-warning">
        <Clock className="mt-px size-3.5 shrink-0" aria-hidden="true" />
        <span>
          Daily model quota used up. It resets {formatResetTime(quota.resets_at)}. Until then only questions asked before
          can be answered, from the cache.
        </span>
      </p>
    )
  }
  if (level !== 'low' || mode !== 'auto') {
    return null
  }
  const noun = quota.remaining === 1 ? 'request' : 'requests'
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1 text-xs text-warning">
      <span className="inline-flex items-center gap-1.5">
        <Gauge className="size-3.5" aria-hidden="true" />
        {quota.remaining} model {noun} left today.
      </span>
      <ModeOffer modes={manualModesFor(null)} onSwitchMode={setMode} lead="Save one per question:" />
    </div>
  )
}
