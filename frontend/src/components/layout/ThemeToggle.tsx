import { Monitor, Moon, Sun } from 'lucide-react'

import { IconButton } from '@/components/kit/Button'
import { useThemeStore, type ThemePreference } from '@/stores/themeStore'

const THEME_ICONS: Record<ThemePreference, typeof Sun> = {
  system: Monitor,
  light: Sun,
  dark: Moon,
}

function themeToggleLabel(preference: ThemePreference): string {
  return `Theme: ${preference}. Change theme`
}

export function ThemeToggle() {
  const preference = useThemeStore((state) => state.preference)
  const cyclePreference = useThemeStore((state) => state.cyclePreference)
  const Icon = THEME_ICONS[preference]

  return <IconButton label={themeToggleLabel(preference)} icon={<Icon />} size="sm" onClick={cyclePreference} />
}
