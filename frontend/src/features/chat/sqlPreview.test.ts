import { describe, expect, it } from 'vitest'

import { sqlPreview } from '@/features/chat/sqlPreview'

const COLUMNS = ['region', 'revenue', 'orders', 'returns', 'margin']
const ROWS = [
  ['North', 1200, 30, 2, 0.4],
  ['South', 900, 22, 1, 0.35],
  ['East', 700, 18, null, 0.3],
  ['West', 650, 15, 0, 0.28],
]

describe('sqlPreview', () => {
  it('keeps the first three rows and four columns', () => {
    const preview = sqlPreview({ columns: COLUMNS, rows: ROWS, row_count: 4, truncated: false })

    expect(preview.columns).toEqual(['region', 'revenue', 'orders', 'returns'])
    expect(preview.rows).toHaveLength(3)
    expect(preview.rows[0]).toHaveLength(4)
    expect(preview.summary).toBe('Showing 3 of 4 rows, 1 more column. The full result is below the answer.')
  })

  it('formats empty cells the same way as the full table', () => {
    const preview = sqlPreview({ columns: COLUMNS, rows: ROWS, row_count: 4, truncated: false })

    expect(preview.rows[2]?.[3]).toBe(sqlPreview({ columns: ['x'], rows: [[null]], row_count: 1, truncated: false }).rows[0]?.[0])
  })

  it('says when the result was cut off', () => {
    const preview = sqlPreview({ columns: ['n'], rows: [[1]], row_count: 1, truncated: true })

    expect(preview.summary).toBe('Showing 1 of at least 1 row. The full result is below the answer.')
  })

  it('reports an empty result plainly', () => {
    expect(sqlPreview({ columns: ['n'], rows: [], row_count: 0, truncated: false }).summary).toBe('No rows matched.')
  })
})
