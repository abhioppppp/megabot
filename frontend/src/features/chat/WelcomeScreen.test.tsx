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
  it('counts the ready files and hands a picked example to the composer', () => {
    const onPick = renderWelcome([SALES])
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Ask about your 1 file')
    const list = screen.getByRole('list', { name: 'Example questions' })
    const buttons = within(list).getAllByRole('button')
    expect(buttons.length).toBeGreaterThan(0)
    expect(buttons.length).toBeLessThanOrEqual(3)
    fireEvent.click(screen.getByRole('button', { name: 'How many rows are in sales, and what columns does it have?' }))
    expect(onPick).toHaveBeenCalledWith('How many rows are in sales, and what columns does it have?')
  })

  it('mentions files that are still processing', () => {
    renderWelcome([SALES, { ...SALES, id: 'notes', filename: 'notes.pdf', status: 'processing', store: 'none' }])
    expect(screen.getByText(/1 more file is still processing/)).toBeTruthy()
  })

  it('asks for an upload and shows no examples with nothing uploaded', () => {
    renderWelcome([])
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Upload a document or table to start')
    expect(screen.queryByRole('list', { name: 'Example questions' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Upload files' })).toBeTruthy()
  })

  it('waits for files to finish before suggesting questions', () => {
    renderWelcome([{ ...SALES, status: 'queued' }])
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('1 file still processing')
    expect(screen.queryByRole('list', { name: 'Example questions' })).toBeNull()
  })
})
