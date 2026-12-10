import { useEffect, useSyncExternalStore } from 'react'

import { applyTheme, resolveTheme, systemPrefersLight, useThemeStore, type ResolvedTheme } from '@/stores/themeStore'

const LIGHT_QUERY = '(prefers-color-scheme: light)'

function subscribeToSystemTheme(onChange: () => void): () => void {
  const query = window.matchMedia(LIGHT_QUERY)
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

export function useResolvedTheme(): ResolvedTheme {
  const preference = useThemeStore((state) => state.preference)
  const prefersLight = useSyncExternalStore(subscribeToSystemTheme, systemPrefersLight)
  return resolveTheme(preference, prefersLight)
}

export function useApplyTheme(): ResolvedTheme {
  const theme = useResolvedTheme()
  useEffect(() => applyTheme(theme), [theme])
  return theme
}
