import type { DatasetTable, SampleValue } from '@/features/documents/documentsApi'

function formatSample(value: SampleValue): string {
  return value === null ? '' : String(value)
}

function tableOrigin(table: DatasetTable): string | null {
  if (table.sheet !== null) {
    return `sheet ${table.sheet}`
  }
  return table.page === null ? null : `page ${table.page}`
}

export function TablePreview({ table }: { table: DatasetTable }) {
  const origin = tableOrigin(table)
  const rowNoun = table.row_count === 1 ? 'row' : 'rows'
  return (
    <article className="grid gap-3 rounded-xl border border-glass-border bg-glass p-3">
      <header className="flex items-baseline justify-between gap-2">
        <code className="truncate text-xs font-semibold text-route-data">{table.table_name}</code>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {origin !== null && `${origin} · `}
          {table.row_count.toLocaleString()} {rowNoun} · {table.columns.length} columns
        </span>
      </header>
      <ul aria-label={`Columns of ${table.table_name}`} className="flex flex-wrap gap-1.5">
        {table.columns.map((column) => (
          <li
            key={column.name}
            title={column.description ?? undefined}
            className="inline-flex items-baseline gap-1.5 rounded-md border border-white/8 bg-white/[0.03] px-2 py-0.5 text-xs"
          >
            <code className="font-medium text-foreground">{column.name}</code>
            <span className="font-mono text-2xs text-muted-foreground uppercase">{column.type}</span>
          </li>
        ))}
      </ul>
      {table.sample_rows.length > 0 && (
        <div className="data-table max-h-64" role="region" aria-label={`Sample rows of ${table.table_name}`} tabIndex={0}>
          <table>
            <thead>
              <tr>
                {table.columns.map((column) => (
                  <th key={column.name}>{column.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.sample_rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((value, columnIndex) => (
                    <td key={columnIndex} className="max-w-40 truncate tabular-nums">
                      {formatSample(value)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}
