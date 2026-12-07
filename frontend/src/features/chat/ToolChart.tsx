import { useId } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { ChartKind, ChartResult } from '@/features/chat/chatApi'
import { formatSqlValue } from '@/features/chat/sqlChart'
import { useMediaQuery } from '@/hooks/useMediaQuery'

const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'
const ANIMATION_MS = 700
const PRIMARY_COLOR = 'var(--color-route-tool)'
const SLICE_COLORS = [
  'var(--color-route-tool)',
  'var(--color-route-documents)',
  'var(--color-route-data)',
  'var(--color-route-chat)',
  'var(--color-route-planner)',
  'var(--color-route-synthesis)',
]
const AXIS_TICK = { fontSize: 11, fill: 'var(--color-muted-foreground)' }
const KIND_LABELS: Record<ChartKind, string> = { bar: 'Bar', line: 'Line', pie: 'Pie' }

export function sliceColor(index: number): string {
  return SLICE_COLORS[index % SLICE_COLORS.length] ?? PRIMARY_COLOR
}

export function chartSummary(chart: ChartResult): string {
  const points = chart.data.length === 1 ? '1 point' : `${chart.data.length} points`
  return `${KIND_LABELS[chart.kind]} chart of ${chart.y_label} by ${chart.x_label}, ${points}`
}

function formatValue(value: unknown): string {
  return formatSqlValue(typeof value === 'number' ? value : null)
}

function ChartBody({ chart, animate }: { chart: ChartResult; animate: boolean }) {
  const animation = { isAnimationActive: animate, animationDuration: ANIMATION_MS }
  const tooltip = <Tooltip formatter={(value) => [formatValue(value), chart.y_label]} />
  if (chart.kind === 'pie') {
    return (
      <PieChart>
        <Pie data={chart.data} dataKey="value" nameKey="label" innerRadius="45%" outerRadius="80%" paddingAngle={2} {...animation}>
          {chart.data.map((point, index) => (
            <Cell key={point.label} fill={sliceColor(index)} stroke="transparent" />
          ))}
        </Pie>
        {tooltip}
        <Legend wrapperStyle={{ fontSize: 11 }} />
      </PieChart>
    )
  }
  const axes = [
    <CartesianGrid key="grid" strokeDasharray="3 3" vertical={false} stroke="var(--color-border)" />,
    <XAxis key="x" dataKey="label" tick={AXIS_TICK} interval="preserveStartEnd" />,
    <YAxis key="y" tick={AXIS_TICK} width={56} tickFormatter={formatValue} />,
  ]
  if (chart.kind === 'line') {
    return (
      <LineChart data={chart.data} margin={{ top: 8, right: 12, bottom: 8, left: 4 }}>
        {axes}
        {tooltip}
        <Line type="monotone" dataKey="value" stroke={PRIMARY_COLOR} strokeWidth={2} dot={{ r: 3 }} {...animation} />
      </LineChart>
    )
  }
  return (
    <BarChart data={chart.data} margin={{ top: 8, right: 12, bottom: 8, left: 4 }}>
      {axes}
      {tooltip}
      <Bar dataKey="value" fill={PRIMARY_COLOR} radius={[4, 4, 0, 0]} {...animation} />
    </BarChart>
  )
}

function ChartTable({ chart }: { chart: ChartResult }) {
  return (
    <details className="text-xs text-muted-foreground">
      <summary className="cursor-pointer select-none hover:text-foreground">Show chart data as a table</summary>
      <div className="mt-1 max-h-60 overflow-auto rounded-md border border-border">
        <table className="w-full text-left">
          <caption className="sr-only">{chart.title}</caption>
          <thead className="sticky top-0 bg-muted">
            <tr>
              <th scope="col" className="px-2 py-1.5 font-semibold">
                {chart.x_label}
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-semibold">
                {chart.y_label}
              </th>
            </tr>
          </thead>
          <tbody>
            {chart.data.map((point) => (
              <tr key={point.label} className="border-t border-border text-foreground">
                <td className="px-2 py-1">{point.label}</td>
                <td className="px-2 py-1 text-right tabular-nums">{formatValue(point.value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

export function ToolChart({ chart }: { chart: ChartResult }) {
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const titleId = useId()
  return (
    <figure aria-labelledby={titleId} className="rise-in grid min-w-0 gap-2 rounded-md border border-route-tool/30 bg-route-tool/5 p-3">
      <figcaption id={titleId} className="text-sm font-medium">
        {chart.title}
      </figcaption>
      {chart.data.length === 0 ? (
        <p className="text-xs text-muted-foreground">The chart query returned no rows.</p>
      ) : (
        <div role="img" aria-label={chartSummary(chart)} className="h-64 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <ChartBody chart={chart} animate={!reducedMotion} />
          </ResponsiveContainer>
        </div>
      )}
      <ChartTable chart={chart} />
    </figure>
  )
}
