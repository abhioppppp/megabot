import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { ChatNotice, type ChatNoticeProps } from '@/features/chat/ChatNotice'
import { isRetryable, manualModesFor } from '@/features/chat/chatNoticeRules'

afterEach(cleanup)

function renderNotice(overrides: Partial<ChatNoticeProps> = {}) {
  const props: ChatNoticeProps = {
    error: { code: 'llm_unavailable', message: 'No model could answer right now.', resetAt: null },
    mode: 'auto',
    failedRoute: null,
    onRetry: vi.fn(),
    onDismiss: vi.fn(),
    onSwitchMode: vi.fn(),
    ...overrides,
  }
  render(
    <TooltipProvider>
      <ChatNotice {...props} />
    </TooltipProvider>,
  )
  return props
}

describe('ChatNotice', () => {
  it('retries a failed run', () => {
    const props = renderNotice()
    expect(screen.getByRole('alert').textContent).toContain('No model could answer right now.')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(props.onRetry).toHaveBeenCalledTimes(1)
  })

  it('offers the manual mode that matches the failed plan after a rate limit', () => {
    const props = renderNotice({
      error: { code: 'rate_limited', message: 'Too many requests this minute.', resetAt: null },
      failedRoute: 'sql',
    })
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Use Data' }))
    expect(props.onSwitchMode).toHaveBeenCalledWith('data')
  })

  it('does not offer a mode switch when a manual mode is already on', () => {
    renderNotice({ error: { code: 'rate_limited', message: 'Too many requests.', resetAt: null }, mode: 'chat' })
    expect(screen.queryByRole('button', { name: /^Use / })).toBeNull()
  })

  it('explains an exhausted quota without a retry', () => {
    renderNotice({
      error: { code: 'quota_exceeded', message: 'The daily OpenRouter quota is used up.', resetAt: '2026-12-09T00:00:00Z' },
    })
    const alert = screen.getByRole('alert')
    expect(alert.textContent).toContain('The daily model quota is used up.')
    expect(alert.textContent).toContain('from the cache')
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull()
  })

  it('can be dismissed', () => {
    const props = renderNotice()
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    expect(props.onDismiss).toHaveBeenCalledTimes(1)
  })
})

describe('notice rules', () => {
  it('knows which failures can be retried', () => {
    expect(isRetryable('rate_limited')).toBe(true)
    expect(isRetryable('request_failed')).toBe(true)
    expect(isRetryable('quota_exceeded')).toBe(false)
    expect(isRetryable('llm_not_configured')).toBe(false)
  })

  it('offers every manual mode when the plan route has no single mode', () => {
    expect(manualModesFor('hybrid').map((option) => option.value)).toEqual(['chat', 'documents', 'data', 'tools'])
    expect(manualModesFor('rag').map((option) => option.value)).toEqual(['documents'])
  })
})
