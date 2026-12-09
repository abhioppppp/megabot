import type { ComponentProps, ReactNode } from 'react'

import { cn } from '@/lib/utils'

export function SkeletonBlock({ className, ...props }: ComponentProps<'div'>) {
  return <div aria-hidden="true" className={cn('skeleton-shimmer rounded-md', className)} {...props} />
}

const TEXT_WIDTHS = ['w-11/12', 'w-4/5', 'w-2/3', 'w-3/4', 'w-1/2']

export function SkeletonText({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn('grid gap-2', className)}>
      {Array.from({ length: lines }, (_, index) => (
        <SkeletonBlock key={index} className={cn('h-3', TEXT_WIDTHS[index % TEXT_WIDTHS.length])} />
      ))}
    </div>
  )
}

export function SkeletonList({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn('grid gap-1.5', className)}>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="flex items-center gap-2 px-2 py-1.5">
          <SkeletonBlock className="size-4 rounded" />
          <SkeletonBlock className={cn('h-3', TEXT_WIDTHS[index % TEXT_WIDTHS.length])} />
        </div>
      ))}
    </div>
  )
}

export function SkeletonTable({ rows = 5, columns = 4, className }: { rows?: number; columns?: number; className?: string }) {
  return (
    <div className={cn('grid gap-2', className)}>
      <div className="flex gap-3 px-1">
        {Array.from({ length: columns }, (_, index) => (
          <SkeletonBlock key={index} className="h-3 flex-1 opacity-70" />
        ))}
      </div>
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="flex gap-3 rounded-lg border border-glass-border px-1 py-2.5">
          {Array.from({ length: columns }, (_, column) => (
            <SkeletonBlock key={column} className={cn('h-3 flex-1', column === 0 ? 'max-w-[40%]' : '')} />
          ))}
        </div>
      ))}
    </div>
  )
}

interface LoadingRegionProps {
  label: string
  children: ReactNode
  className?: string
}

export function LoadingRegion({ label, children, className }: LoadingRegionProps) {
  return (
    <div role="status" aria-busy="true" aria-live="polite" className={className}>
      <span className="sr-only">{label}</span>
      {children}
    </div>
  )
}
