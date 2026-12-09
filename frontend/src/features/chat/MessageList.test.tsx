import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { MessageList, type DisplayMessage } from '@/features/chat/MessageList'
import { giveElementsSize } from '@/test/elementSize'

function userMessage(index: number): DisplayMessage {
  return {
    key: `m-${index}`,
    messageId: `m-${index}`,
    runId: null,
    streaming: false,
    role: 'user',
    content: `Question number ${index}`,
    citations: [],
    extra: null,
    tool: null,
    feedback: null,
  }
}

function ScrollingList({ count }: { count: number }) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const messages = Array.from({ length: count }, (_, index) => userMessage(index))
  return (
    <div ref={scrollRef} data-testid="scroller" style={{ height: 600, overflowY: 'auto' }}>
      <MessageList
        messages={messages}
        threadId="t-1"
        openSource={() => undefined}
        canRegenerate={false}
        onRegenerate={() => undefined}
        scrollRef={scrollRef}
      />
    </div>
  )
}

function renderList(count: number) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScrollingList count={count} />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('MessageList', () => {
  it('renders every message of a normal-length chat', () => {
    renderList(12)
    expect(screen.getAllByText(/^Question number/)).toHaveLength(12)
  })

  it('windows a chat with more than 200 messages', async () => {
    giveElementsSize(600, 600)
    renderList(250)
    const rendered = await screen.findAllByText(/^Question number/)
    expect(rendered.length).toBeGreaterThan(0)
    expect(rendered.length).toBeLessThan(50)
  })
})
