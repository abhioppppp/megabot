import { useHotkeys, type HotkeyItem } from '@mantine/hooks'

import { ACTION_SHORTCUTS, MODE_SHORTCUTS, type ShortcutAction } from '@/features/shell/shortcutCatalog'
import type { ShellCommands } from '@/features/shell/useShellCommands'

const IGNORE_NOTHING: string[] = []

function handlerFor(action: ShortcutAction, commands: ShellCommands): () => void {
  const handlers: Record<ShortcutAction, () => void> = {
    palette: commands.togglePalette,
    newChat: commands.newChat,
    toggleTrace: commands.toggleTrace,
    searchChats: commands.searchChats,
    focusComposer: commands.focusComposer,
    settings: commands.openSettings,
    shortcuts: commands.openShortcuts,
  }
  return handlers[action]
}

function actionHotkeys(commands: ShellCommands, worksWhileTyping: boolean): HotkeyItem[] {
  return ACTION_SHORTCUTS.filter((shortcut) => shortcut.worksWhileTyping === worksWhileTyping).map((shortcut) => [
    shortcut.hotkey,
    handlerFor(shortcut.action, commands),
  ])
}

function modeHotkeys(commands: ShellCommands): HotkeyItem[] {
  return MODE_SHORTCUTS.map((shortcut) => [shortcut.hotkey, () => commands.setMode(shortcut.mode), { usePhysicalKeys: true }])
}

export function useGlobalShortcuts(commands: ShellCommands) {
  useHotkeys([...actionHotkeys(commands, true), ...modeHotkeys(commands)], IGNORE_NOTHING)
  useHotkeys(actionHotkeys(commands, false))
}
