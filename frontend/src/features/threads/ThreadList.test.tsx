import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import type { Thread } from '@/features/chat/chatApi'
import { ThreadList } from '@/features/threads/ThreadList'
import { giveElementsSize } from '@/test/elementSize'

const NOW = new Date()
const LONG_AGO = new Date(NOW.getFullYear() - 1, 0, 15).toISOString()

const THREADS: Thread[] = [
  { id: 't-sales', title: 'Sales review', created_at: NOW.toISOString(), pinned_at: null },
  { id: 't-hiring', title: 'Hiring plan', created_at: LONG_AGO, pinned_at: null },
  { id: 't-roadmap', title: 'Roadmap', created_at: LONG_AGO, pinned_at: LONG_AGO },
]

function jsonResponse(body: unknown, status: number = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function fakeApi(input: RequestInfo | URL, init?: RequestInit): Response {
  const url = String(input)
  const method = init?.method ?? 'GET'
  if (method === 'GET' && url.endsWith('/threads')) {
    return jsonResponse({ threads: THREADS })
  }
  if (method === 'PATCH') {
    const id = url.split('/').pop() ?? ''
    const original = THREADS.find((thread) => thread.id === id)
    return jsonResponse({ ...original, ...(JSON.parse(String(init?.body)) as object) })
  }
  if (method === 'DELETE') {
    return new Response(null, { status: 204 })
  }
  return jsonResponse({ detail: 'Not found' }, 404)
}

let fetchMock: Mock

beforeEach(() => {
  fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => fakeApi(input, init))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function renderList() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TooltipProvider>
        <MemoryRouter>
          <ThreadList />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  )
}

function requestsWith(method: string): [string, RequestInit][] {
  return fetchMock.mock.calls
    .map(([input, init]) => [String(input), (init ?? {}) as RequestInit] as [string, RequestInit])
    .filter(([, init]) => init.method === method)
}

describe('ThreadList', () => {
  it('groups chats into pinned, today and earlier sections', async () => {
    renderList()

    const pinned = await screen.findByRole('region', { name: 'Pinned' })
    expect(within(pinned).getByText('Roadmap')).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Today' })).getByText('Sales review')).toBeTruthy()
    expect(within(screen.getByRole('region', { name: 'Earlier' })).getByText('Hiring plan')).toBeTruthy()
  })

  it('filters chats by title after typing in the search box', async () => {
    renderList()
    await screen.findByText('Sales review')

    fireEvent.change(screen.getByRole('searchbox', { name: 'Search chats' }), { target: { value: 'hiring' } })

    await waitFor(() => expect(screen.queryByText('Sales review')).toBeNull())
    expect(screen.getByText('Hiring plan')).toBeTruthy()
  })

  it('shows an empty state with a clear button when nothing matches', async () => {
    renderList()
    await screen.findByText('Sales review')

    fireEvent.change(screen.getByRole('searchbox', { name: 'Search chats' }), { target: { value: 'budget' } })
    fireEvent.click(await screen.findByRole('button', { name: 'Clear search' }))

    expect(await screen.findByText('Sales review')).toBeTruthy()
  })

  it('renames a chat in place with F2 and Enter', async () => {
    renderList()
    const link = await screen.findByRole('link', { name: /Sales review/ })

    fireEvent.keyDown(link, { key: 'F2' })
    const field = screen.getByRole('textbox', { name: 'Chat title' })
    fireEvent.change(field, { target: { value: '  Q4   sales ' } })
    fireEvent.keyDown(field, { key: 'Enter' })

    expect(await screen.findByText('Q4 sales')).toBeTruthy()
    const [[url, init]] = requestsWith('PATCH') as [[string, RequestInit]]
    expect(url).toMatch(/\/threads\/t-sales$/)
    expect(JSON.parse(String(init.body))).toEqual({ title: 'Q4 sales' })
  })

  it('cancels a rename with Escape without calling the API', async () => {
    renderList()
    const link = await screen.findByRole('link', { name: /Sales review/ })

    fireEvent.keyDown(link, { key: 'F2' })
    const field = screen.getByRole('textbox', { name: 'Chat title' })
    fireEvent.change(field, { target: { value: 'Something else' } })
    fireEvent.keyDown(field, { key: 'Escape' })

    expect(await screen.findByText('Sales review')).toBeTruthy()
    expect(requestsWith('PATCH')).toHaveLength(0)
  })

  it('asks for confirmation before deleting a chat', async () => {
    renderList()
    const link = await screen.findByRole('link', { name: /Hiring plan/ })

    fireEvent.keyDown(link, { key: 'Delete' })
    const dialog = await screen.findByRole('alertdialog')
    expect(within(dialog).getByText(/Hiring plan/)).toBeTruthy()
    expect(requestsWith('DELETE')).toHaveLength(0)

    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))

    await waitFor(() => expect(requestsWith('DELETE')).toHaveLength(1))
    expect(requestsWith('DELETE')[0]?.[0]).toMatch(/\/threads\/t-hiring$/)
  })

  it('windows a list of more than 200 chats instead of rendering every row', async () => {
    const many = Array.from({ length: 250 }, (_, index) => ({
      id: `t-${index}`,
      title: `Chat number ${index}`,
      created_at: LONG_AGO,
      pinned_at: null,
    }))
    fetchMock.mockImplementation(async () => jsonResponse({ threads: many }))
    giveElementsSize(260, 400)
    renderList()
    const list = await screen.findByRole('list', { name: 'All chats' })
    const rendered = within(list).getAllByRole('link')
    expect(rendered.length).toBeGreaterThan(0)
    expect(rendered.length).toBeLessThan(50)
    expect(rendered[0]?.textContent).toContain('Chat number 0')
  })
})
