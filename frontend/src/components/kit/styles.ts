import { cva, type VariantProps } from 'class-variance-authority'

import { cn } from '@/lib/utils'

export type RouteTone = 'documents' | 'data' | 'tool' | 'chat' | 'planner' | 'synthesis' | 'hybrid' | 'refused'

export const ROUTE_TONE_STYLES: Record<RouteTone, string> = {
  documents: 'border-route-documents/40 bg-route-documents/10 text-route-documents',
  data: 'border-route-data/40 bg-route-data/10 text-route-data',
  tool: 'border-route-tool/40 bg-route-tool/10 text-route-tool',
  chat: 'border-route-chat/40 bg-route-chat/10 text-route-chat',
  planner: 'border-route-planner/40 bg-route-planner/10 text-route-planner',
  synthesis: 'border-route-synthesis/30 bg-route-synthesis/10 text-route-synthesis',
  hybrid: 'border-violet-soft/40 bg-gradient-to-r from-route-documents/15 via-violet/15 to-route-data/15 text-violet-soft',
  refused: 'border-destructive/40 bg-destructive/10 text-destructive',
}

export const buttonVariants = cva(
  'inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 rounded-lg font-medium whitespace-nowrap transition-[background-color,border-color,color,opacity,box-shadow] motion-fast outline-none select-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-45 aria-busy:cursor-progress aria-invalid:border-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'aurora-gradient border-0 text-white shadow-glow-sm hover:opacity-90',
        secondary: 'glass text-foreground hover:bg-glass-strong hover:border-white/20',
        outline: 'border border-input bg-transparent text-foreground hover:bg-accent',
        ghost: 'bg-transparent text-muted-foreground hover:bg-accent hover:text-foreground',
        danger: 'border border-destructive/40 bg-destructive/15 text-destructive hover:bg-destructive/25',
        link: 'h-auto px-0 text-violet-soft underline-offset-4 hover:underline',
      },
      size: {
        xs: "h-6 gap-1 px-2 text-xs [&_svg:not([class*='size-'])]:size-3",
        sm: "h-8 gap-1.5 px-3 text-sm [&_svg:not([class*='size-'])]:size-4",
        md: "h-9 px-4 text-sm [&_svg:not([class*='size-'])]:size-4",
        lg: "h-11 px-6 text-base [&_svg:not([class*='size-'])]:size-5",
      },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
)

export const iconButtonSizes = cva('', {
  variants: {
    size: {
      xs: "size-6 rounded-md [&_svg:not([class*='size-'])]:size-3.5",
      sm: "size-8 [&_svg:not([class*='size-'])]:size-4",
      md: "size-9 [&_svg:not([class*='size-'])]:size-4",
      lg: "size-11 [&_svg:not([class*='size-'])]:size-5",
    },
  },
  defaultVariants: { size: 'md' },
})

type ButtonVariant = NonNullable<VariantProps<typeof buttonVariants>['variant']>
type ButtonSize = NonNullable<VariantProps<typeof buttonVariants>['size']>

export function iconButtonClassName(variant: Exclude<ButtonVariant, 'link'> = 'ghost', size: ButtonSize = 'md'): string {
  return cn(buttonVariants({ variant }), 'px-0', iconButtonSizes({ size }))
}
