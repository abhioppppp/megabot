import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { SidebarDocuments } from '@/components/layout/SidebarDocuments'

afterEach(cleanup)

function renderWith(statuses: string[]) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  queryClient.setQueryData(
    ['documents'],
    statuses.map((status, index) => ({ id: `doc-${index}`, filename: `file-${index}.pdf`, status })),
  )
  render(
    <QueryClientProvider client={queryClient}>
      <SidebarDocuments />
    </QueryClientProvider>,
  )
}

describe('SidebarDocuments', () => {
  it('is named by its visible text and described by the file count', () => {
    renderWith(['ready'])
    const button = screen.getByRole('button', { name: 'Documents', description: '1 file' })
    expect(button.hasAttribute('aria-label')).toBe(false)
  })

  it('describes files still processing', () => {
    renderWith(['ready', 'queued', 'processing', 'ready', 'ready', 'ready', 'ready', 'ready'])
    expect(screen.getByRole('button', { name: 'Documents', description: '8 files, 2 processing' })).toBeTruthy()
  })
})
