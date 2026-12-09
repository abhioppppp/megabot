import { Menu, PanelRight, Search } from 'lucide-react'

import { Button, IconButton } from '@/components/kit/Button'
import { ariaKeysFor, keysFor } from '@/features/shell/shortcutCatalog'
import { isApplePlatform, shortcutLabel, shortcutText } from '@/lib/shortcuts'

interface TopBarProps {
  showSidebarButton: boolean
  showTraceButton: boolean
  traceOpen: boolean
  onOpenSidebar: () => void
  onOpenPalette: () => void
  onToggleTrace: () => void
}

export function TopBar({ showSidebarButton, showTraceButton, traceOpen, onOpenSidebar, onOpenPalette, onToggleTrace }: TopBarProps) {
  if (!showSidebarButton && !showTraceButton) {
    return null
  }
  const apple = isApplePlatform()
  return (
    <div className="flex h-12 shrink-0 items-center justify-between gap-2 px-3">
      {showSidebarButton ? (
        <div className="flex items-center gap-1">
          <IconButton label="Open sidebar" icon={<Menu />} onClick={onOpenSidebar} />
          <IconButton
            label="Command palette"
            icon={<Search />}
            shortcut={keysFor('palette').map((key) => shortcutLabel(key, apple))}
            onClick={onOpenPalette}
          />
        </div>
      ) : (
        <span />
      )}
      {showTraceButton && (
        <Button
          variant="ghost"
          size="sm"
          onClick={onToggleTrace}
          aria-pressed={traceOpen}
          aria-keyshortcuts={ariaKeysFor('toggleTrace', apple)}
          title={`Toggle the trace panel (${shortcutText(keysFor('toggleTrace'), apple)})`}
        >
          <PanelRight aria-hidden="true" />
          Trace
        </Button>
      )}
    </div>
  )
}
