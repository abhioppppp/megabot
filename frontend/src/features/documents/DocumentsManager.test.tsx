import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { documentItem } from '@/features/documents/documentFixtures'
import { DocumentsManager } from '@/features/documents/DocumentsManager'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { DOCUMENTS_KEY } from '@/features/documents/queries'
import { useUploadStore } from '@/stores/uploadStore'

const DOCUMENTS: DocumentItem[] = [
  documentItem('report', { filename: 'report.pdf', size_bytes: 300, created_at: '2026-12-03T00:00:00Z' }),
  documentItem('sales', { filename: 'sales.csv', store: 'sql', detected_type: 'structured', size_bytes: 900, created_at: '2026-12-01T00:00:00Z' }),
  documentItem('notes', { filename: 'notes.md', size_bytes: 600, created_at: '2026-12-02T00:00:00Z' }),
]

const fetchMock = vi.fn()

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function renderManager() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  queryClient.setQueryData(DOCUMENTS_KEY, DOCUMENTS)
  render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <DocumentsManager detailsId={null} onDetailsChange={() => undefined} />
      </TooltipProvider>
    </QueryClientProvider>,
  )
  return queryClient
}

function rowNames(): string[] {
  const table = screen.getByRole('table')
  return within(table)
    .getAllByRole('row')
    .slice(1)
    .map((row) => within(row).getAllByRole('button')[0]?.getAttribute('title') ?? '')
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  useUploadStore.setState({ entries: [] })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('DocumentsManager', () => {
  it('lists the newest documents first and sorts by a clicked column', () => {
    renderManager()
    expect(rowNames()).toEqual(['report.pdf', 'notes.md', 'sales.csv'])
    const sizeHeader = screen.getByRole('button', { name: 'Size' })
    fireEvent.click(sizeHeader)
    expect(sizeHeader.closest('th')?.getAttribute('aria-sort')).toBe('descending')
    expect(rowNames()).toEqual(['sales.csv', 'notes.md', 'report.pdf'])
    fireEvent.click(sizeHeader)
    expect(rowNames()).toEqual(['report.pdf', 'notes.md', 'sales.csv'])
  })

  it('searches by file name and can clear the filters', async () => {
    renderManager()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search documents' }), { target: { value: 'zzz' } })
    expect(await screen.findByText('No documents match')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect(rowNames()).toHaveLength(3))
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search documents' }), { target: { value: 'SALES' } })
    await waitFor(() => expect(rowNames()).toEqual(['sales.csv']))
    expect(screen.getByText('Showing 1 of 3')).toBeTruthy()
  })

  it('deletes selected documents after confirming and restores the ones that fail', async () => {
    fetchMock.mockImplementation(async (url: string, init: RequestInit) => {
      if (init.method !== 'DELETE') {
        return jsonResponse({ documents: DOCUMENTS.filter((document) => document.id !== 'report') })
      }
      return url.endsWith('/documents/sales')
        ? jsonResponse({ detail: 'The document is being processed' }, 409)
        : new Response(null, { status: 204 })
    })
    const queryClient = renderManager()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select report.pdf' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select sales.csv' }))
    expect(screen.getByText('2 selected')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Delete 2' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(within(dialog).getByText('Delete 2 documents?')).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete 2' }))

    await waitFor(() => {
      const ids = (queryClient.getQueryData<DocumentItem[]>(DOCUMENTS_KEY) ?? []).map((document) => document.id)
      expect(ids).toEqual(['sales', 'notes'])
    })
    const deletes = fetchMock.mock.calls.filter(([, init]) => (init as RequestInit).method === 'DELETE')
    expect(deletes.map(([url]) => String(url).split('/').at(-1)).sort()).toEqual(['report', 'sales'])
  })

  it('does not let a document that is processing be selected', () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
    queryClient.setQueryData(DOCUMENTS_KEY, [documentItem('busy', { status: 'processing', step: 'parse_document' })])
    render(
      <QueryClientProvider client={queryClient}>
        <TooltipProvider>
          <DocumentsManager detailsId={null} onDetailsChange={() => undefined} />
        </TooltipProvider>
      </QueryClientProvider>,
    )
    expect(screen.getByRole('checkbox', { name: 'Select busy.pdf' }).hasAttribute('disabled')).toBe(true)
    expect(screen.getByText('Parse…')).toBeTruthy()
  })
})
