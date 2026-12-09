const MAC_SYMBOLS: Record<string, string> = { Mod: '⌘', Alt: '⌥', Shift: '⇧', Ctrl: '⌃', Enter: '↵' }
const OTHER_LABELS: Record<string, string> = { Mod: 'Ctrl', Enter: 'Enter' }

export function isApplePlatform(): boolean {
  if (typeof navigator === 'undefined') {
    return false
  }
  return /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent)
}

export function shortcutLabel(key: string, apple: boolean = isApplePlatform()): string {
  return apple ? (MAC_SYMBOLS[key] ?? key) : (OTHER_LABELS[key] ?? key)
}

export function shortcutText(keys: string[], apple: boolean = isApplePlatform()): string {
  return keys.map((key) => shortcutLabel(key, apple)).join(apple ? '' : '+')
}
