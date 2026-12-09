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

import type { ChartResult } from '@/features/chat/chatApi'
import { formatChartValue as formatValue, PRIMARY_COLOR, sliceColor } from '@/features/chat/toolChartText'

const ANIMATION_MS = 700
const AXIS_TICK = { fontSize: 11, fill: 'var(--color-muted-foreground)' }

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

export default function ToolChartCanvas({ chart, animate }: { chart: ChartResult; animate: boolean }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <ChartBody chart={chart} animate={animate} />
    </ResponsiveContainer>
  )
}
