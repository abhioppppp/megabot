import { Kbd, KbdGroup } from '@/components/ui/kbd'
import { isApplePlatform, shortcutLabel, shortcutText } from '@/lib/shortcuts'
import { cn } from '@/lib/utils'

interface ShortcutProps {
  keys: string[]
  className?: string
}

export function Shortcut({ keys, className }: ShortcutProps) {
  const apple = isApplePlatform()
  return (
    <KbdGroup className={cn('font-mono', className)} aria-label={shortcutText(keys, apple)}>
      {keys.map((key) => (
        <Kbd
          key={key}
          className={cn(
            'border border-white/10 bg-white/5 font-mono text-2xs text-muted-foreground',
            /^[A-Z]$/.test(key) && 'font-sans font-semibold',
          )}
        >
          {shortcutLabel(key, apple)}
        </Kbd>
      ))}
    </KbdGroup>
  )
}
