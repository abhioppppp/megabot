import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { CommandPalette } from '@/features/shell/CommandPalette'
import type { ShellCommands } from '@/features/shell/useShellCommands'
import { useLayoutStore } from '@/stores/layoutStore'

const THREADS = { threads: [{ id: 't-1', title: 'Quarterly numbers', created_at: '2026-12-01T10:00:00Z', pinned_at: null }] }
const DOCUMENTS = { documents: [{ id: 'd-1', filename: 'handbook.pdf', status: 'ready' }] }

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

function fakeCommands(showsTrace: boolean = true): ShellCommands {
  return {
    layout: { sidebarDocked: true, traceDocked: true, showsTrace, traceOpen: true },
    isUploading: false,
    togglePalette: vi.fn(),
    openShortcuts: vi.fn(),
    newChat: vi.fn(),
    openThread: vi.fn(),
    openDocuments: vi.fn(),
    openDocument: vi.fn(),
    openSettings: vi.fn(),
    toggleTrace: vi.fn(),
    searchChats: vi.fn(),
    focusComposer: vi.fn(),
    setMode: vi.fn(),
    uploadDocuments: vi.fn(),
  }
}

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => jsonResponse(String(input).includes('/threads') ? THREADS : DOCUMENTS)),
  )
  act(() => useLayoutStore.getState().setPaletteOpen(true))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  act(() => useLayoutStore.getState().setPaletteOpen(false))
})

function renderPalette(commands: ShellCommands) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CommandPalette commands={commands} />
    </QueryClientProvider>,
  )
}

function search(text: string) {
  fireEvent.change(screen.getByRole('combobox', { name: 'Search commands, chats and documents' }), {
    target: { value: text },
  })
}

describe('CommandPalette', () => {
  it('lists actions, answer modes, chats and documents', async () => {
    renderPalette(fakeCommands())

    expect(screen.getByRole('option', { name: /New chat/ })).toBeTruthy()
    expect(screen.getByRole('option', { name: /Hide trace panel/ })).toBeTruthy()
    expect(screen.getByRole('option', { name: /Documents.*Answer from your documents/ })).toBeTruthy()
    expect(await screen.findByRole('option', { name: /Quarterly numbers/ })).toBeTruthy()
    expect(await screen.findByRole('option', { name: /handbook\.pdf/ })).toBeTruthy()
  })

  it('hides the trace toggle where the page has no trace panel', () => {
    renderPalette(fakeCommands(false))

    expect(screen.queryByRole('option', { name: /trace panel/ })).toBeNull()
  })

  it('runs the selected command and closes the palette', () => {
    const commands = fakeCommands()
    renderPalette(commands)

    search('settings')
    fireEvent.click(screen.getByRole('option', { name: /Open settings/ }))

    expect(commands.openSettings).toHaveBeenCalledTimes(1)
    expect(useLayoutStore.getState().paletteOpen).toBe(false)
  })

  it('switches the answer mode', () => {
    const commands = fakeCommands()
    renderPalette(commands)

    search('data')
    fireEvent.click(screen.getByRole('option', { name: /Query your tables/ }))

    expect(commands.setMode).toHaveBeenCalledWith('data')
  })

  it('opens a chat found by its title', async () => {
    const commands = fakeCommands()
    renderPalette(commands)

    search('quarterly')
    fireEvent.click(await screen.findByRole('option', { name: /Quarterly numbers/ }))

    expect(commands.openThread).toHaveBeenCalledWith('t-1')
  })
})
