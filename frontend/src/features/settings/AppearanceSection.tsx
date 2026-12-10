import { Monitor, Moon, Sun, type LucideIcon } from 'lucide-react'
import { useId } from 'react'

import { Surface } from '@/components/kit/Surface'
import { cn } from '@/lib/utils'
import { useThemeStore, type ThemePreference } from '@/stores/themeStore'

interface ThemeOption {
  value: ThemePreference
  label: string
  icon: LucideIcon
}

const THEME_OPTIONS: readonly ThemeOption[] = [
  { value: 'system', label: 'System', icon: Monitor },
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
]

export function AppearanceSection() {
  const preference = useThemeStore((state) => state.preference)
  const setPreference = useThemeStore((state) => state.setPreference)
  const headingId = useId()

  return (
    <Surface className="flex flex-wrap items-center justify-between gap-3">
      <div className="grid gap-0.5">
        <p id={headingId} className="text-sm font-medium">Theme</p>
        <p className="text-xs text-muted-foreground">System follows your device's light or dark setting.</p>
      </div>
      <div role="radiogroup" aria-labelledby={headingId} className="inline-flex gap-1 rounded-xl border border-glass-border p-1">
        {THEME_OPTIONS.map(({ value, label, icon: Icon }) => {
          const selected = value === preference
          return (
            <label
              key={value}
              className={cn(
                'inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] px-3 py-1.5 text-xs font-medium transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring',
                selected ? 'bg-tint/10 text-foreground shadow-sm' : 'text-muted-foreground hover:bg-tint/5 hover:text-foreground',
              )}
            >
              <input
                type="radio"
                name="theme"
                value={value}
                checked={selected}
                onChange={() => setPreference(value)}
                className="sr-only"
              />
              <Icon className="size-3.5" aria-hidden="true" />
              {label}
            </label>
          )
        })}
      </div>
    </Surface>
  )
}
