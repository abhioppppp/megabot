import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { WelcomeScreen } from '@/features/chat/WelcomeScreen'
import type { DocumentItem } from '@/features/documents/documentsApi'

afterEach(cleanup)

const SALES: DocumentItem = {
  id: 'sales',
  filename: 'sales.csv',
  mime_type: 'text/csv',
  size_bytes: 10,
  version: 1,
  previous_version_id: null,
  status: 'ready',
  step: null,
  error: null,
  detected_type: 'structured',
  store: 'sql',
  router_confidence: 0.95,
  route_override: null,
  created_at: '2026-12-01T00:00:00Z',
}

function renderWelcome(documents: DocumentItem[]) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  queryClient.setQueryData(['documents'], documents)
  const onPick = vi.fn()
  render(
    <QueryClientProvider client={queryClient}>
      <WelcomeScreen onPick={onPick} />
    </QueryClientProvider>,
  )
  return onPick
}

describe('WelcomeScreen', () => {
  it('suggests four table questions and hands the picked one to the composer', () => {
    const onPick = renderWelcome([SALES])
    const list = screen.getByRole('list', { name: 'Suggested questions' })
    const buttons = within(list).getAllByRole('button')
    expect(buttons).toHaveLength(4)
    fireEvent.click(screen.getByRole('button', { name: /Describe sales/ }))
    expect(onPick).toHaveBeenCalledWith('What columns does sales have, and what does each one mean?')
  })

  it('suggests general questions with nothing uploaded', () => {
    renderWelcome([])
    expect(screen.getByRole('button', { name: /Explain a concept/ })).toBeTruthy()
  })
})
