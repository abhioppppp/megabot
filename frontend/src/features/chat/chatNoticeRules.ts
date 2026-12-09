import { MODE_OPTIONS, type ModeOption } from '@/features/chat/modeOptions'
import type { PlanRoute } from '@/features/trace/planView'
import type { ChatMode } from '@/stores/chatOptionsStore'

const NOT_RETRYABLE: ReadonlySet<string> = new Set([
  'quota_exceeded',
  'llm_not_configured',
  'http_401',
  'http_403',
  'http_404',
  'http_422',
])

const ROUTE_MODE: Partial<Record<PlanRoute, ChatMode>> = {
  chat: 'chat',
  rag: 'documents',
  sql: 'data',
  tool: 'tools',
}

const RESET_TIME_FORMAT = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZoneName: 'short',
})

export function isRetryable(code: string): boolean {
  return !NOT_RETRYABLE.has(code)
}

export function manualModesFor(route: PlanRoute | null): ModeOption[] {
  const manual = MODE_OPTIONS.filter((option) => option.value !== 'auto')
  const preferred = route === null ? undefined : ROUTE_MODE[route]
  const match = manual.find((option) => option.value === preferred)
  return match === undefined ? manual : [match]
}

export function formatResetTime(resetAt: string): string {
  const date = new Date(resetAt)
  return Number.isNaN(date.getTime()) ? resetAt : RESET_TIME_FORMAT.format(date)
}
