import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ChartResult } from '@/features/chat/chatApi'
import { SourceChips } from '@/features/chat/SourceChips'
import { ToolChart } from '@/features/chat/ToolChart'
import { chartSummary, sliceColor } from '@/features/chat/toolChartText'

const CHART: ChartResult = {
  type: 'chart',
  kind: 'bar',
  title: 'Total of revenue by region',
  x_label: 'region',
  y_label: 'Total of revenue',
  data: [
    { label: 'North', value: 150 },
    { label: 'South', value: 80.5 },
  ],
}

beforeEach(() => {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('ToolChart', () => {
  it('names the chart and describes it for screen readers', () => {
    render(<ToolChart chart={CHART} />)
    expect(screen.getByRole('figure', { name: 'Total of revenue by region' })).toBeTruthy()
    expect(screen.getByRole('img', { name: 'Bar chart of Total of revenue by region, 2 points' })).toBeTruthy()
  })

  it('keeps a text table of the data under the chart', () => {
    render(<ToolChart chart={CHART} />)
    const table = screen.getByRole('table', { hidden: true })
    const rows = within(table).getAllByRole('row', { hidden: true })
    expect(rows.map((row) => row.textContent)).toEqual(['regionTotal of revenue', 'North150', 'South80.5'])
  })

  it('says when there is nothing to draw', () => {
    render(<ToolChart chart={{ ...CHART, kind: 'pie', data: [] }} />)
    expect(screen.getByText('The chart query returned no rows.')).toBeTruthy()
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('summarises line and pie charts and cycles route colours for slices', () => {
    expect(chartSummary({ ...CHART, kind: 'line', data: [{ label: 'Jan', value: 1 }] })).toBe(
      'Line chart of Total of revenue by region, 1 point',
    )
    expect(sliceColor(0)).toBe('var(--color-route-tool)')
    expect(sliceColor(6)).toBe(sliceColor(0))
  })
})

describe('Wikipedia source chips', () => {
  it('links to the page in a new tab without leaking the opener', () => {
    render(
      <SourceChips
        citations={[]}
        extra={null}
        tools={[]}
        links={[{ title: 'Alan Turing', url: 'https://en.wikipedia.org/wiki/Alan_Turing' }]}
        openSource={() => undefined}
      />,
    )
    const link = screen.getByRole('link', { name: /Alan Turing/ })
    expect(link.getAttribute('href')).toBe('https://en.wikipedia.org/wiki/Alan_Turing')
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  })
})
