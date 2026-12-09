import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { RouteBadge, StatusBadge } from '@/components/kit/Badge'
import { Button, IconButton } from '@/components/kit/Button'
import { EmptyState, ErrorState } from '@/components/kit/States'
import { TooltipProvider } from '@/components/ui/tooltip'
import { shortcutText } from '@/lib/shortcuts'
import { Inbox } from 'lucide-react'

afterEach(cleanup)

describe('kit components', () => {
  it('disables a loading button and marks it busy', () => {
    const onClick = vi.fn()
    render(<Button loading onClick={onClick}>Save</Button>)
    const button = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    expect(button.getAttribute('aria-busy')).toBe('true')
  })

  it('gives icon buttons an accessible name and keyboard hint', () => {
    render(
      <TooltipProvider>
        <IconButton label="Send message" shortcut={['Enter']} icon={<span />} />
      </TooltipProvider>,
    )
    const button = screen.getByRole('button', { name: 'Send message' })
    expect(button.getAttribute('aria-keyshortcuts')).toBe('Enter')
  })

  it('renders route and status badges with their tone', () => {
    render(
      <>
        <RouteBadge tone="data">Data</RouteBadge>
        <StatusBadge tone="error">Failed</StatusBadge>
      </>,
    )
    expect(screen.getByText('Data').getAttribute('data-tone')).toBe('data')
    expect(screen.getByText('Failed').closest('[data-tone]')?.getAttribute('data-tone')).toBe('error')
  })

  it('calls retry from the error state', () => {
    const onRetry = vi.fn()
    render(<ErrorState message="Rate limited" onRetry={onRetry} />)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('shows the empty state title and action', () => {
    render(<EmptyState icon={Inbox} title="No documents" action={<button type="button">Upload</button>} />)
    expect(screen.getByText('No documents')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Upload' })).toBeTruthy()
  })

  it('formats shortcuts for each platform', () => {
    expect(shortcutText(['Mod', 'K'], false)).toBe('Ctrl+K')
    expect(shortcutText(['Mod', 'K'], true)).toBe('⌘K')
  })
})
