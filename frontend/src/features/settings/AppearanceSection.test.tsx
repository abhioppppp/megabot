import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { AppearanceSection } from '@/features/settings/AppearanceSection'
import { useThemeStore } from '@/stores/themeStore'

describe('AppearanceSection', () => {
  beforeEach(() => {
    useThemeStore.setState({ preference: 'system' })
  })

  afterEach(() => {
    cleanup()
  })

  it('shows the saved preference as the checked option', () => {
    useThemeStore.setState({ preference: 'dark' })
    render(<AppearanceSection />)
    expect(screen.getByRole<HTMLInputElement>('radio', { name: 'Dark' }).checked).toBe(true)
    expect(screen.getByRole<HTMLInputElement>('radio', { name: 'System' }).checked).toBe(false)
  })

  it('stores the chosen theme', () => {
    render(<AppearanceSection />)
    fireEvent.click(screen.getByRole('radio', { name: 'Light' }))
    expect(useThemeStore.getState().preference).toBe('light')
    expect(screen.getByRole<HTMLInputElement>('radio', { name: 'Light' }).checked).toBe(true)
  })
})
