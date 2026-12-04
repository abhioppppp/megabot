import type { SqlResultExtra, SqlValue } from '@/features/chat/chatApi'

export const MAX_CHART_ROWS = 30

export interface BarChartSpec {
  labelColumn: string
  valueColumn: string
  points: { label: string; value: number }[]
}

function isTextColumn(rows: SqlValue[][], index: number): boolean {
  return rows.every((row) => row[index] === null || typeof row[index] === 'string')
}

function isNumericColumn(rows: SqlValue[][], index: number): boolean {
  return rows.some((row) => typeof row[index] === 'number') && rows.every((row) => row[index] === null || typeof row[index] === 'number')
}

function chartColumns(rows: SqlValue[][]): [number, number] | null {
  if (isTextColumn(rows, 0) && isNumericColumn(rows, 1)) {
    return [0, 1]
  }
  if (isNumericColumn(rows, 0) && isTextColumn(rows, 1)) {
    return [1, 0]
  }
  return null
}

export function barChartSpec(result: Pick<SqlResultExtra, 'columns' | 'rows' | 'truncated'>): BarChartSpec | null {
  const { columns, rows } = result
  if (columns.length !== 2 || rows.length === 0 || rows.length > MAX_CHART_ROWS || result.truncated) {
    return null
  }
  const indexes = chartColumns(rows)
  if (indexes === null) {
    return null
  }
  const [labelIndex, valueIndex] = indexes
  return {
    labelColumn: columns[labelIndex] ?? '',
    valueColumn: columns[valueIndex] ?? '',
    points: rows.map((row) => ({
      label: row[labelIndex] === null ? '(empty)' : String(row[labelIndex]),
      value: typeof row[valueIndex] === 'number' ? row[valueIndex] : 0,
    })),
  }
}

export function formatSqlValue(value: SqlValue): string {
  if (value === null) {
    return '—'
  }
  if (typeof value === 'number') {
    return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 4 })
  }
  return value
}
