import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { PlanCard } from '@/features/chat/PlanCard'
import { planFromData, type PlanView } from '@/features/trace/planView'
import { planData } from '@/features/trace/traceFixtures'

afterEach(cleanup)

function plan(route: string, extra: Record<string, unknown> = {}): PlanView {
  const view = planFromData(planData(route, extra))
  if (view === null) {
    throw new Error('invalid plan fixture')
  }
  return view
}

function renderCard(view: PlanView | null, running = false) {
  return render(
    <TooltipProvider>
      <PlanCard plan={view} running={running} />
    </TooltipProvider>,
  )
}

describe('PlanCard', () => {
  it.each([
    ['chat', 'Chat'],
    ['rag', 'Documents'],
    ['sql', 'Data'],
    ['tool', 'Tool'],
    ['hybrid', 'Hybrid'],
  ])('renders the %s route', (route, label) => {
    renderCard(plan(route, route === 'hybrid' ? { plan: { combine: ['documents', 'data'] } } : {}))
    expect(screen.getByTestId('route-pill').textContent).toBe(label)
    expect(screen.getByText(`Use ${route}.`)).toBeTruthy()
  })

  it('shows hybrid parts and dropped parts with their reason', () => {
    renderCard(
      plan('hybrid', {
        plan: { combine: ['documents', 'data'] },
        dropped: [{ part: 'tool', reason: 'there is no tool named send_email' }],
      }),
    )
    expect(screen.getByText('Documents')).toBeTruthy()
    expect(screen.getByText('Data')).toBeTruthy()
    expect(screen.getByLabelText('Tool dropped: there is no tool named send_email')).toBeTruthy()
  })

  it('shows a refused plan and a planning placeholder', () => {
    renderCard(plan('chat', { plan: { safe: false } }))
    expect(screen.getByTestId('route-pill').textContent).toBe('Refused')
    cleanup()
    renderCard(null, true)
    expect(screen.getByText('Planning how to answer…')).toBeTruthy()
  })

  it('renders nothing without a plan when the run is over', () => {
    const { container } = renderCard(null, false)
    expect(container.textContent).toBe('')
  })
})
