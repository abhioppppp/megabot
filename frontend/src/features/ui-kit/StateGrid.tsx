import type { ReactNode } from 'react'

import { ALL_STATES, type DemoState } from '@/features/ui-kit/demoStates'

interface StateGridProps {
  rows: { label: string; render: (state: DemoState) => ReactNode; states?: readonly DemoState[] }[]
}

export function StateGrid({ rows }: StateGridProps) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-y-2 text-left">
        <thead>
          <tr className="text-2xs tracking-wide text-muted-foreground uppercase">
            <th scope="col" className="pr-4 font-medium">Variant</th>
            {ALL_STATES.map((state) => (
              <th key={state} scope="col" className="px-2 font-medium">
                {state}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row" className="pr-4 align-middle font-mono text-xs font-normal text-muted-foreground">
                {row.label}
              </th>
              {ALL_STATES.map((state) => (
                <td key={state} className="px-2 align-middle">
                  {(row.states ?? ALL_STATES).includes(state) ? row.render(state) : <span className="text-2xs text-muted-foreground/50">n/a</span>}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

interface KitSectionProps {
  id: string
  title: string
  description?: string
  children: ReactNode
}

export function KitSection({ id, title, description, children }: KitSectionProps) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="glass grid scroll-mt-6 gap-4 rounded-2xl p-5">
      <div className="grid gap-1">
        <h2 id={`${id}-title`} className="text-base font-semibold">
          {title}
        </h2>
        {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
      </div>
      {children}
    </section>
  )
}
