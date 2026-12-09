import { lazy, Suspense, useId } from 'react'

import type { ChartResult } from '@/features/chat/chatApi'
import { chartSummary, formatChartValue } from '@/features/chat/toolChartText'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { REDUCED_MOTION_QUERY } from '@/lib/motion'

const ToolChartCanvas = lazy(() => import('@/features/chat/ToolChartCanvas'))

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
                <td className="px-2 py-1 text-right tabular-nums">{formatChartValue(point.value)}</td>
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
          <Suspense fallback={<div className="h-full w-full animate-pulse rounded-md bg-white/5" />}>
            <ToolChartCanvas chart={chart} animate={!reducedMotion} />
          </Suspense>
        </div>
      )}
      <ChartTable chart={chart} />
    </figure>
  )
}
