import {
  createSortedRowModel,
  type ColumnDef,
  rowSortingFeature,
  sortFns,
  tableFeatures,
  useTable,
} from '@tanstack/react-table'
import { ArrowDown, ArrowUp, BarChart3, ChevronRight, Database, Table2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { SqlResultExtra, SqlValue } from '@/features/chat/chatApi'
import { MarkdownMessage } from '@/features/chat/MarkdownMessage'
import { barChartSpec, formatSqlValue, type BarChartSpec } from '@/features/chat/sqlChart'

type ResultRow = SqlValue[]

const RESULT_FEATURES = tableFeatures({ rowSortingFeature, sortedRowModel: createSortedRowModel(), sortFns })
type ResultColumn = ColumnDef<typeof RESULT_FEATURES, ResultRow>

function toSqlValue(value: unknown): SqlValue {
  return typeof value === 'string' || typeof value === 'number' ? value : null
}

function useResultColumns(columns: string[]): ResultColumn[] {
  return useMemo(
    () =>
      columns.map(
        (name, index): ResultColumn => ({
          id: `column-${index}`,
          header: name,
          accessorFn: (row) => row[index] ?? null,
          cell: (info) => formatSqlValue(toSqlValue(info.getValue())),
        }),
      ),
    [columns],
  )
}

function SortIcon({ direction }: { direction: false | 'asc' | 'desc' }) {
  if (direction === 'asc') {
    return <ArrowUp className="size-3" />
  }
  if (direction === 'desc') {
    return <ArrowDown className="size-3" />
  }
  return null
}

function ResultTable({ result }: { result: SqlResultExtra }) {
  const columns = useResultColumns(result.columns)
  const table = useTable({ features: RESULT_FEATURES, columns, data: result.rows })
  return (
    <div className="max-h-80 overflow-auto rounded-md border border-border">
      <table className="w-full text-left text-xs">
        <thead className="sticky top-0 bg-muted">
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th key={header.id} className="px-2 py-1.5 font-semibold whitespace-nowrap">
                  <button
                    type="button"
                    onClick={header.column.getToggleSortingHandler()}
                    className="inline-flex items-center gap-1 hover:text-violet-soft"
                  >
                    <table.FlexRender header={header} />
                    <SortIcon direction={header.column.getIsSorted()} />
                  </button>
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} className="border-t border-border">
              {row.getAllCells().map((cell) => (
                <td key={cell.id} className="px-2 py-1 tabular-nums">
                  <table.FlexRender cell={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function ResultChart({ spec }: { spec: BarChartSpec }) {
  return (
    <div className="h-64 w-full rounded-md border border-border p-2">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={spec.points} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} interval="preserveStartEnd" />
          <YAxis tick={{ fontSize: 11 }} width={56} />
          <Tooltip formatter={(value) => [formatSqlValue(typeof value === 'number' ? value : null), spec.valueColumn]} />
          <Bar dataKey="value" fill="var(--color-primary)" radius={[3, 3, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

function rowSummary(result: SqlResultExtra): string {
  const shown = result.rows.length
  const total = result.truncated ? `${result.row_count}+` : String(result.row_count)
  const time = result.elapsed_ms === null ? '' : ` · ${result.elapsed_ms} ms`
  return shown < result.row_count || result.truncated ? `Showing ${shown} of ${total} rows${time}` : `${total} rows${time}`
}

function SqlCode({ result }: { result: SqlResultExtra }) {
  const [open, setOpen] = useState(result.error !== null)
  return (
    <div className="grid gap-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="inline-flex w-fit items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
      >
        <ChevronRight className={open ? 'size-3.5 rotate-90 transition-transform' : 'size-3.5 transition-transform'} />
        {result.error === null ? 'SQL' : 'Last SQL tried'}
      </button>
      {open && (
        <div className="grid gap-1">
          <MarkdownMessage content={`\`\`\`sql\n${result.sql}\n\`\`\``} />
          {result.explanation !== '' && <p className="text-xs text-muted-foreground">{result.explanation}</p>}
        </div>
      )}
    </div>
  )
}

function TablesUsed({ result }: { result: SqlResultExtra }) {
  if (result.tables_used.length === 0) {
    return null
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
      <Database className="size-3.5" />
      {result.tables_used.map((table) => (
        <Badge key={table.table_name} variant="secondary" title={table.table_name}>
          {table.label}
        </Badge>
      ))}
    </div>
  )
}

export function SqlResult({ result }: { result: SqlResultExtra }) {
  const chart = useMemo(() => barChartSpec(result), [result])
  const [showChart, setShowChart] = useState(false)
  const hasRows = result.error === null && result.columns.length > 0
  return (
    <section aria-label="Query result" className="mt-3 grid min-w-0 grid-cols-[minmax(0,1fr)] gap-2 border-t border-border pt-3">
      <TablesUsed result={result} />
      {hasRows && (
        <>
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">{rowSummary(result)}</span>
            {chart !== null && (
              <Button type="button" variant="outline" size="xs" onClick={() => setShowChart(!showChart)}>
                {showChart ? <Table2 /> : <BarChart3 />}
                {showChart ? 'Table' : 'Bar chart'}
              </Button>
            )}
          </div>
          {showChart && chart !== null ? <ResultChart spec={chart} /> : <ResultTable result={result} />}
        </>
      )}
      <SqlCode result={result} />
    </section>
  )
}
