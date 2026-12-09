import type { VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import { Slot } from 'radix-ui'
import type { ComponentProps, ReactNode } from 'react'

import { Kbd, KbdGroup } from '@/components/ui/kbd'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { buttonVariants, iconButtonSizes } from '@/components/kit/styles'
import { cn } from '@/lib/utils'

type ButtonVariant = NonNullable<VariantProps<typeof buttonVariants>['variant']>
type ButtonSize = NonNullable<VariantProps<typeof buttonVariants>['size']>

export interface ButtonProps extends ComponentProps<'button'> {
  variant?: ButtonVariant
  size?: ButtonSize
  loading?: boolean
  asChild?: boolean
}

export function Button({ variant, size, loading = false, asChild = false, disabled, className, children, ...props }: ButtonProps) {
  const sharedProps = {
    'data-variant': variant ?? 'secondary',
    className: cn(buttonVariants({ variant, size }), className),
    'aria-busy': loading || undefined,
  }
  if (asChild) {
    return (
      <Slot.Root {...sharedProps} {...props}>
        {children}
      </Slot.Root>
    )
  }
  return (
    <button {...sharedProps} disabled={disabled || loading} {...props}>
      {loading ? <Loader2 className="animate-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  )
}

export interface IconButtonProps extends Omit<ComponentProps<'button'>, 'children' | 'aria-label'> {
  label: string
  icon: ReactNode
  variant?: Exclude<ButtonVariant, 'link'>
  size?: ButtonSize
  shortcut?: string[]
  loading?: boolean
  showTooltip?: boolean
}

function TooltipLabel({ label, shortcut }: { label: string; shortcut?: string[] }) {
  return (
    <span className="inline-flex items-center gap-2">
      {label}
      {shortcut && shortcut.length > 0 ? (
        <KbdGroup>
          {shortcut.map((key) => (
            <Kbd key={key}>{key}</Kbd>
          ))}
        </KbdGroup>
      ) : null}
    </span>
  )
}

export function IconButton({
  label,
  icon,
  variant = 'ghost',
  size,
  shortcut,
  loading = false,
  showTooltip = true,
  disabled,
  className,
  type = 'button',
  ...props
}: IconButtonProps) {
  const button = (
    <button
      type={type}
      aria-label={label}
      aria-busy={loading || undefined}
      aria-keyshortcuts={shortcut?.join('+')}
      disabled={disabled || loading}
      className={cn(buttonVariants({ variant }), 'px-0', iconButtonSizes({ size }), className)}
      {...props}
    >
      {loading ? <Loader2 className="animate-spin" aria-hidden="true" /> : icon}
    </button>
  )
  if (!showTooltip) {
    return button
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>{button}</TooltipTrigger>
      <TooltipContent>
        <TooltipLabel label={label} shortcut={shortcut} />
      </TooltipContent>
    </Tooltip>
  )
}
