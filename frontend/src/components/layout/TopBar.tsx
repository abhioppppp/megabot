import { Menu, PanelRight } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { TRACE_SHORTCUT_LABEL } from '@/features/trace/TracePanel'

interface TopBarProps {
  showSidebarButton: boolean
  showTraceButton: boolean
  traceOpen: boolean
  onOpenSidebar: () => void
  onToggleTrace: () => void
}

export function TopBar({ showSidebarButton, showTraceButton, traceOpen, onOpenSidebar, onToggleTrace }: TopBarProps) {
  if (!showSidebarButton && !showTraceButton) {
    return null
  }
  return (
    <div className="flex h-12 shrink-0 items-center justify-between gap-2 px-3">
      {showSidebarButton ? (
        <Button variant="ghost" size="icon" onClick={onOpenSidebar} aria-label="Open sidebar">
          <Menu />
        </Button>
      ) : (
        <span />
      )}
      {showTraceButton && (
        <Button
          variant="ghost"
          size="sm"
          onClick={onToggleTrace}
          aria-pressed={traceOpen}
          aria-keyshortcuts="Control+."
          title={`Toggle the trace panel (${TRACE_SHORTCUT_LABEL})`}
          className="gap-1.5 text-muted-foreground"
        >
          <PanelRight aria-hidden="true" />
          Trace
        </Button>
      )}
    </div>
  )
}
