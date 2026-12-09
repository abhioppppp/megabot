import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { formatSqlValue, type BarChartSpec } from '@/features/chat/sqlChart'

export default function SqlBarChart({ spec }: { spec: BarChartSpec }) {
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
