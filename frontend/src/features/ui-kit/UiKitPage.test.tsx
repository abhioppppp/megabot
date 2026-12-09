import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { UiKitPage } from '@/features/ui-kit/UiKitPage'

afterEach(cleanup)

function renderKit() {
  render(
    <TooltipProvider>
      <UiKitPage />
    </TooltipProvider>,
  )
}

describe('UI kit page', () => {
  it('shows every section', () => {
    renderKit()
    for (const title of ['Buttons', 'Badges', 'Keyboard hints', 'Fields', 'Tabs and scroll areas', 'Overlays', 'Surfaces', 'Empty, error and loading states', 'Toasts', 'Motion']) {
      expect(screen.getByRole('heading', { level: 2, name: title })).toBeTruthy()
    }
  })

  it('shows each button variant in the default, hover, focus, disabled and loading states', () => {
    renderKit()
    const buttons = screen.getByRole('region', { name: 'Buttons' })
    const forcedHover = within(buttons).getAllByRole('button').filter((button) => button.getAttribute('data-force-state') === 'hover')
    const forcedFocus = within(buttons).getAllByRole('button').filter((button) => button.getAttribute('data-force-state') === 'focus')
    const busy = within(buttons).getAllByRole('button').filter((button) => button.getAttribute('aria-busy') === 'true')
    expect(forcedHover.length).toBeGreaterThanOrEqual(9)
    expect(forcedFocus.length).toBeGreaterThanOrEqual(9)
    expect(busy.length).toBeGreaterThanOrEqual(9)
    expect(busy.every((button) => (button as HTMLButtonElement).disabled)).toBe(true)
  })

  it('marks invalid fields for assistive technology', () => {
    renderKit()
    expect(screen.getByRole('textbox', { name: 'Input error' }).getAttribute('aria-invalid')).toBe('true')
  })

  it('announces errors as alerts with a retry action', () => {
    renderKit()
    const alerts = screen.getAllByRole('alert')
    expect(alerts.some((alert) => within(alert).queryByRole('button', { name: 'Try again' }) !== null)).toBe(true)
  })
})
