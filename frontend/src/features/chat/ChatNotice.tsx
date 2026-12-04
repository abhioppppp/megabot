import { AlertCircle, Clock } from 'lucide-react'

import type { ChatStreamError } from '@/stores/chatStreamStore'

const RESET_TIME_FORMAT = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZoneName: 'short',
})

function formatResetTime(resetAt: string): string {
  const date = new Date(resetAt)
  return Number.isNaN(date.getTime()) ? resetAt : RESET_TIME_FORMAT.format(date)
}

function QuotaNotice({ resetAt }: { resetAt: string | null }) {
  return (
    <div
      role="alert"
      className="flex gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"
    >
      <Clock className="mt-0.5 size-4 shrink-0" />
      <div>
        <p className="font-medium">The daily model quota is used up.</p>
        <p>
          {resetAt === null
            ? 'Try again after the quota resets.'
            : `It resets at ${formatResetTime(resetAt)}. You can send messages again after that.`}
        </p>
      </div>
    </div>
  )
}

function ErrorNotice({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="flex gap-3 rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive"
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0" />
      <p>{message}</p>
    </div>
  )
}

export function ChatNotice({ error }: { error: ChatStreamError }) {
  if (error.code === 'quota_exceeded') {
    return <QuotaNotice resetAt={error.resetAt} />
  }
  return <ErrorNotice message={error.message} />
}
