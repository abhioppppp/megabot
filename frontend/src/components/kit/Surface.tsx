import { cva, type VariantProps } from 'class-variance-authority'
import { Slot } from 'radix-ui'
import type { ComponentProps } from 'react'

import { cn } from '@/lib/utils'

const surfaceVariants = cva('rounded-xl', {
  variants: {
    tone: {
      glass: 'glass',
      strong: 'glass-strong',
      trace: 'border border-trace-border bg-trace',
      popover: 'border border-glass-border bg-popover shadow-float',
      plain: 'border border-border bg-transparent',
    },
    padding: {
      none: '',
      sm: 'p-3',
      md: 'p-4',
      lg: 'p-6',
    },
    interactive: {
      true: 'transition-[background-color,border-color] motion-fast hover:border-white/20 hover:bg-glass-strong',
      false: '',
    },
  },
  defaultVariants: { tone: 'glass', padding: 'md', interactive: false },
})

export interface SurfaceProps extends ComponentProps<'div'>, VariantProps<typeof surfaceVariants> {
  asChild?: boolean
}

export function Surface({ tone, padding, interactive, asChild = false, className, ...props }: SurfaceProps) {
  const Component = asChild ? Slot.Root : 'div'
  return <Component className={cn(surfaceVariants({ tone, padding, interactive }), className)} {...props} />
}

export function SurfaceHeader({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('flex flex-wrap items-center justify-between gap-2', className)} {...props} />
}

export function SurfaceTitle({ className, ...props }: ComponentProps<'h3'>) {
  return <h3 className={cn('text-sm font-semibold text-foreground', className)} {...props} />
}

export function SurfaceDescription({ className, ...props }: ComponentProps<'p'>) {
  return <p className={cn('text-xs text-muted-foreground', className)} {...props} />
}
