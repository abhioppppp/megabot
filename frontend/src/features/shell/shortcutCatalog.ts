import { MODE_OPTIONS } from '@/features/chat/modeOptions'
import type { ChatMode } from '@/stores/chatOptionsStore'

export type ShortcutAction =
  | 'palette'
  | 'newChat'
  | 'toggleTrace'
  | 'searchChats'
  | 'focusComposer'
  | 'settings'
  | 'shortcuts'

export type ShortcutGroup = 'General' | 'Chat' | 'Answer mode' | 'Chat list'

export interface ShortcutDefinition {
  id: string
  group: ShortcutGroup
  description: string
  keys: string[]
}

export interface ActionShortcut extends ShortcutDefinition {
  action: ShortcutAction
  hotkey: string
  worksWhileTyping: boolean
}

export interface ModeShortcut extends ShortcutDefinition {
  mode: ChatMode
  hotkey: string
}

export const ACTION_SHORTCUTS: readonly ActionShortcut[] = [
  { id: 'palette', action: 'palette', group: 'General', description: 'Open the command palette', keys: ['Mod', 'K'], hotkey: 'mod+K', worksWhileTyping: true },
  { id: 'shortcuts', action: 'shortcuts', group: 'General', description: 'Show keyboard shortcuts', keys: ['?'], hotkey: 'shift+?', worksWhileTyping: false },
  { id: 'settings', action: 'settings', group: 'General', description: 'Open settings', keys: ['Mod', ','], hotkey: 'mod+,', worksWhileTyping: true },
  { id: 'new-chat', action: 'newChat', group: 'Chat', description: 'Start a new chat', keys: ['Mod', 'Shift', 'O'], hotkey: 'mod+shift+O', worksWhileTyping: true },
  { id: 'focus-composer', action: 'focusComposer', group: 'Chat', description: 'Focus the message box', keys: ['Shift', 'Esc'], hotkey: 'shift+Escape', worksWhileTyping: true },
  { id: 'toggle-trace', action: 'toggleTrace', group: 'Chat', description: 'Show or hide the reasoning trace', keys: ['Mod', '.'], hotkey: 'mod+.', worksWhileTyping: true },
  { id: 'search-chats', action: 'searchChats', group: 'Chat list', description: 'Search chats', keys: ['/'], hotkey: '/', worksWhileTyping: false },
]

export const MODE_SHORTCUTS: readonly ModeShortcut[] = MODE_OPTIONS.map((option, index) => ({
  id: `mode-${option.value}`,
  mode: option.value,
  group: 'Answer mode',
  description: `Switch to ${option.name}`,
  keys: ['Alt', String(index + 1)],
  hotkey: `alt+Digit${index + 1}`,
}))

const REFERENCE_SHORTCUTS: readonly ShortcutDefinition[] = [
  { id: 'send', group: 'Chat', description: 'Send the message', keys: ['Enter'] },
  { id: 'new-line', group: 'Chat', description: 'New line in the message', keys: ['Shift', 'Enter'] },
  { id: 'rename', group: 'Chat list', description: 'Rename the focused chat', keys: ['F2'] },
  { id: 'delete', group: 'Chat list', description: 'Delete the focused chat', keys: ['Del'] },
  { id: 'close', group: 'General', description: 'Close a dialog, menu or drawer', keys: ['Esc'] },
]

const GROUP_ORDER: readonly ShortcutGroup[] = ['General', 'Chat', 'Answer mode', 'Chat list']

export interface ShortcutSection {
  group: ShortcutGroup
  shortcuts: ShortcutDefinition[]
}

export function shortcutSections(): ShortcutSection[] {
  const all: ShortcutDefinition[] = [...ACTION_SHORTCUTS, ...REFERENCE_SHORTCUTS, ...MODE_SHORTCUTS]
  return GROUP_ORDER.map((group) => ({ group, shortcuts: all.filter((shortcut) => shortcut.group === group) }))
}

export function keysFor(action: ShortcutAction): string[] {
  return ACTION_SHORTCUTS.find((shortcut) => shortcut.action === action)?.keys ?? []
}

export function ariaKeysFor(action: ShortcutAction, apple: boolean): string {
  return keysFor(action)
    .map((key) => (key === 'Mod' ? (apple ? 'Meta' : 'Control') : key))
    .join('+')
}
