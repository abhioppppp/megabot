import { lazy, Suspense } from 'react'

import type { ShellCommands } from '@/features/shell/useShellCommands'
import { useOpenedOnce } from '@/hooks/useOpenedOnce'
import { useLayoutStore } from '@/stores/layoutStore'

const CommandPalette = lazy(() =>
  import('@/features/shell/CommandPalette').then((module) => ({ default: module.CommandPalette })),
)
const ShortcutsDialog = lazy(() =>
  import('@/features/shell/ShortcutsDialog').then((module) => ({ default: module.ShortcutsDialog })),
)

export function LazyCommandPalette({ commands }: { commands: ShellCommands }) {
  const opened = useOpenedOnce(useLayoutStore((state) => state.paletteOpen))
  if (!opened) {
    return null
  }
  return (
    <Suspense fallback={null}>
      <CommandPalette commands={commands} />
    </Suspense>
  )
}

export function LazyShortcutsDialog() {
  const opened = useOpenedOnce(useLayoutStore((state) => state.shortcutsOpen))
  if (!opened) {
    return null
  }
  return (
    <Suspense fallback={null}>
      <ShortcutsDialog />
    </Suspense>
  )
}
