import type { SqlResultExtra } from '@/features/chat/chatApi'
import { formatSqlValue } from '@/features/chat/sqlChart'

export const PREVIEW_ROWS = 3
export const PREVIEW_COLUMNS = 4

export interface SqlPreview {
  columns: string[]
  rows: string[][]
  summary: string
}

function rowsLabel(count: number): string {
  return count === 1 ? '1 row' : `${count} rows`
}

function previewSummary(result: Pick<SqlResultExtra, 'row_count' | 'truncated' | 'columns'>, shownRows: number): string {
  const total = result.truncated ? `at least ${rowsLabel(result.row_count)}` : rowsLabel(result.row_count)
  const hiddenColumns = result.columns.length - PREVIEW_COLUMNS
  const columnsNote = hiddenColumns > 0 ? `, ${hiddenColumns} more ${hiddenColumns === 1 ? 'column' : 'columns'}` : ''
  if (result.row_count === 0) {
    return 'No rows matched.'
  }
  return `Showing ${shownRows} of ${total}${columnsNote}. The full result is below the answer.`
}

export function sqlPreview(result: Pick<SqlResultExtra, 'columns' | 'rows' | 'row_count' | 'truncated'>): SqlPreview {
  const columns = result.columns.slice(0, PREVIEW_COLUMNS)
  const rows = result.rows
    .slice(0, PREVIEW_ROWS)
    .map((row) => columns.map((_column, index) => formatSqlValue(row[index] ?? null)))
  return { columns, rows, summary: previewSummary(result, rows.length) }
}
