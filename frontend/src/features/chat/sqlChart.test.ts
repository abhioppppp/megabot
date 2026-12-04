import { describe, expect, it } from 'vitest'

import { barChartSpec, formatSqlValue, MAX_CHART_ROWS } from '@/features/chat/sqlChart'

describe('barChartSpec', () => {
  it('charts one text column against one numeric column', () => {
    const spec = barChartSpec({
      columns: ['region', 'total'],
      rows: [
        ['North', 150],
        ['South', 80.5],
        [null, 3],
      ],
      truncated: false,
    })

    expect(spec?.labelColumn).toBe('region')
    expect(spec?.valueColumn).toBe('total')
    expect(spec?.points).toEqual([
      { label: 'North', value: 150 },
      { label: 'South', value: 80.5 },
      { label: '(empty)', value: 3 },
    ])
  })

  it('accepts the numeric column first', () => {
    expect(barChartSpec({ columns: ['n', 'name'], rows: [[2, 'a']], truncated: false })?.labelColumn).toBe('name')
  })

  it('refuses results that do not fit a bar chart', () => {
    const tooMany = Array.from({ length: MAX_CHART_ROWS + 1 }, (_, index) => [`r${index}`, index])
    expect(barChartSpec({ columns: ['a', 'b', 'c'], rows: [['x', 1, 2]], truncated: false })).toBeNull()
    expect(barChartSpec({ columns: ['a', 'b'], rows: [['x', 'y']], truncated: false })).toBeNull()
    expect(barChartSpec({ columns: ['a', 'b'], rows: [[1, 2]], truncated: false })).toBeNull()
    expect(barChartSpec({ columns: ['a', 'b'], rows: tooMany, truncated: false })).toBeNull()
    expect(barChartSpec({ columns: ['a', 'b'], rows: [['x', 1]], truncated: true })).toBeNull()
    expect(barChartSpec({ columns: ['a', 'b'], rows: [], truncated: false })).toBeNull()
  })
})

describe('formatSqlValue', () => {
  it('formats nulls and numbers for display', () => {
    expect(formatSqlValue(null)).toBe('—')
    expect(formatSqlValue('North')).toBe('North')
    expect(formatSqlValue(3)).toBe((3).toLocaleString())
  })
})
