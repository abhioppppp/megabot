import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { Composer } from '@/features/chat/Composer'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'

afterEach(cleanup)

beforeEach(() => {
  useChatOptionsStore.setState({ mode: 'auto', scopedDocumentIds: [] })
})

function renderComposer(onSend: (content: string, options: unknown) => void) {
  const queryClient = new QueryClient()
  queryClient.setQueryData(['documents'], [])
  return render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <Composer threadId={undefined} isStreaming={false} onSend={onSend} onStop={() => undefined} />
      </TooltipProvider>
    </QueryClientProvider>,
  )
}

describe('ModeSwitch', () => {
  it.each([
    ['Chat', 'chat'],
    ['Docs', 'documents'],
    ['Data', 'data'],
    ['Tools', 'tools'],
    ['Auto', 'auto'],
  ])('sends the %s mode as the %s override', (label, mode) => {
    const onSend = vi.fn()
    renderComposer(onSend)
    fireEvent.click(screen.getByRole('radio', { name: label }))
    expect(screen.getByRole('radio', { name: label }).getAttribute('aria-checked')).toBe('true')
    const textarea = screen.getByLabelText('Message')
    fireEvent.change(textarea, { target: { value: 'How many presidents?' } })
    fireEvent.keyDown(textarea, { key: 'Enter' })
    expect(onSend).toHaveBeenCalledWith('How many presidents?', { mode, documentIds: null })
  })

  it('moves between modes with the arrow keys', () => {
    renderComposer(vi.fn())
    fireEvent.keyDown(screen.getByRole('radiogroup', { name: 'Answer mode' }), { key: 'ArrowRight' })
    expect(useChatOptionsStore.getState().mode).toBe('chat')
  })

  it('keeps Shift+Enter for a new line', () => {
    const onSend = vi.fn()
    renderComposer(onSend)
    const textarea = screen.getByLabelText('Message')
    fireEvent.change(textarea, { target: { value: 'line one' } })
    fireEvent.keyDown(textarea, { key: 'Enter', shiftKey: true })
    expect(onSend).not.toHaveBeenCalled()
  })
})
