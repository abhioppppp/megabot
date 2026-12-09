import type { ChartKind, ChartResult } from '@/features/chat/chatApi'
import { formatSqlValue } from '@/features/chat/sqlChart'

export const PRIMARY_COLOR = 'var(--color-route-tool)'

const SLICE_COLORS = [
  'var(--color-route-tool)',
  'var(--color-route-documents)',
  'var(--color-route-data)',
  'var(--color-route-chat)',
  'var(--color-route-planner)',
  'var(--color-route-synthesis)',
]

const KIND_LABELS: Record<ChartKind, string> = { bar: 'Bar', line: 'Line', pie: 'Pie' }

export function formatChartValue(value: unknown): string {
  return formatSqlValue(typeof value === 'number' ? value : null)
}

export function sliceColor(index: number): string {
  return SLICE_COLORS[index % SLICE_COLORS.length] ?? PRIMARY_COLOR
}

export function chartSummary(chart: ChartResult): string {
  const points = chart.data.length === 1 ? '1 point' : `${chart.data.length} points`
  return `${KIND_LABELS[chart.kind]} chart of ${chart.y_label} by ${chart.x_label}, ${points}`
}
