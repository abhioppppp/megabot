import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ErrorBoundary } from '@/components/ErrorBoundary'

let shouldThrow = true

function Fragile() {
  if (shouldThrow) {
    throw new Error('Kaboom in the chat view')
  }
  return <p>Recovered content</p>
}

beforeEach(() => {
  shouldThrow = true
  vi.spyOn(console, 'error').mockImplementation(() => undefined)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ErrorBoundary', () => {
  it('shows a recovery screen with the error details', () => {
    render(
      <ErrorBoundary variant="page">
        <Fragile />
      </ErrorBoundary>,
    )

    expect(screen.getByRole('heading', { level: 1, name: 'Something went wrong' })).toBeTruthy()
    expect(screen.getByText('Kaboom in the chat view')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Go to chats' }).getAttribute('href')).toBe('/')
  })

  it('renders the children again after Try again once the problem is gone', () => {
    render(
      <ErrorBoundary>
        <Fragile />
      </ErrorBoundary>,
    )

    shouldThrow = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(screen.getByText('Recovered content')).toBeTruthy()
  })

  it('resets on its own when the reset key changes', () => {
    const { rerender } = render(
      <ErrorBoundary variant="region" resetKey="/c/one">
        <Fragile />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('heading', { level: 2, name: 'Something went wrong' })).toBeTruthy()

    shouldThrow = false
    rerender(
      <ErrorBoundary variant="region" resetKey="/documents">
        <Fragile />
      </ErrorBoundary>,
    )

    expect(screen.getByText('Recovered content')).toBeTruthy()
  })
})
