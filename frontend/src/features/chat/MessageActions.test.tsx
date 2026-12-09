import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import type { ChatMessage } from '@/features/chat/chatApi'
import { MessageActions } from '@/features/chat/MessageActions'
import { threadKeys } from '@/features/chat/queries'

const REPLY: ChatMessage = {
  id: 'reply-1',
  role: 'assistant',
  content: 'The answer.',
  citations: [],
  extra: null,
  tool: null,
  feedback: null,
  created_at: '2026-12-08T10:00:00Z',
}

const fetchMock = vi.fn()

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function RatedActions({ onRegenerate, canRegenerate }: { onRegenerate: () => void; canRegenerate: boolean }) {
  const { data } = useQuery<ChatMessage[]>({ queryKey: threadKeys.messages('thread-1'), queryFn: () => [REPLY] })
  const reply = data?.[0] ?? REPLY
  return (
    <MessageActions
      threadId="thread-1"
      messageId={reply.id}
      runId={null}
      content={reply.content}
      feedback={reply.feedback ?? null}
      canRegenerate={canRegenerate}
      onRegenerate={onRegenerate}
    />
  )
}

function renderActions(canRegenerate = true) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  queryClient.setQueryData(threadKeys.messages('thread-1'), [REPLY])
  const onRegenerate = vi.fn()
  render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <RatedActions onRegenerate={onRegenerate} canRegenerate={canRegenerate} />
      </TooltipProvider>
    </QueryClientProvider>,
  )
  return { onRegenerate, queryClient }
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('MessageActions', () => {
  it('rates an answer optimistically and sends the vote', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ message_id: 'reply-1', feedback: 'up' }))
    renderActions()
    fireEvent.click(screen.getByRole('button', { name: 'Good answer' }))
    const pressed = await screen.findByRole('button', { name: 'Marked as a good answer' })
    expect(pressed.getAttribute('aria-pressed')).toBe('true')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/threads/thread-1/messages/reply-1/feedback')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(String(init.body))).toEqual({ value: 'up' })
  })

  it('rolls the vote back when saving fails', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ detail: 'Message not found' }, 404))
    renderActions()
    fireEvent.click(screen.getByRole('button', { name: 'Bad answer' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Bad answer' }).getAttribute('aria-pressed')).toBe('false'))
  })

  it('offers regenerate only when allowed', () => {
    const { onRegenerate } = renderActions(true)
    fireEvent.click(screen.getByRole('button', { name: 'Regenerate answer' }))
    expect(onRegenerate).toHaveBeenCalledTimes(1)
    cleanup()
    renderActions(false)
    expect(screen.queryByRole('button', { name: 'Regenerate answer' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Copy answer' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'View trace' })).toBeTruthy()
  })
})
