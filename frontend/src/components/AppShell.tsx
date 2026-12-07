import { useEffect } from 'react'
import { Outlet, useMatch } from 'react-router'

import { Sidebar } from '@/components/layout/Sidebar'
import { TopBar } from '@/components/layout/TopBar'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { TracePanel } from '@/features/trace/TracePanel'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { DOCKED_SIDEBAR_QUERY, DOCKED_TRACE_PANEL_QUERY } from '@/lib/breakpoints'
import { useLayoutStore } from '@/stores/layoutStore'

const DRAWER_SURFACE = 'border-glass-border bg-[#0d1018]/95 p-0 backdrop-blur-xl'

function SidebarArea({ docked }: { docked: boolean }) {
  const open = useLayoutStore((state) => state.sidebarDrawerOpen)
  const setOpen = useLayoutStore((state) => state.setSidebarDrawerOpen)
  if (docked) {
    return (
      <aside className="w-[264px] shrink-0 border-r border-glass-border bg-sidebar backdrop-blur-[20px]">
        <Sidebar />
      </aside>
    )
  }
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="left" className={`${DRAWER_SURFACE} data-[side=left]:w-[264px]`}>
        <SheetTitle className="sr-only">Navigation</SheetTitle>
        <Sidebar onNavigate={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  )
}

function TraceArea({ docked }: { docked: boolean }) {
  const panelOpen = useLayoutStore((state) => state.tracePanelOpen)
  const drawerOpen = useLayoutStore((state) => state.traceDrawerOpen)
  const setPanelOpen = useLayoutStore((state) => state.setTracePanelOpen)
  const setDrawerOpen = useLayoutStore((state) => state.setTraceDrawerOpen)
  if (docked) {
    return panelOpen ? (
      <aside className="w-[440px] shrink-0 border-l border-trace-border">
        <TracePanel onClose={() => setPanelOpen(false)} />
      </aside>
    ) : null
  }
  return (
    <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
      <SheetContent
        side="right"
        showCloseButton={false}
        className={`${DRAWER_SURFACE} data-[side=right]:w-[440px] data-[side=right]:max-w-[92vw] data-[side=right]:sm:max-w-[440px]`}
      >
        <SheetTitle className="sr-only">Reasoning trace</SheetTitle>
        <TracePanel onClose={() => setDrawerOpen(false)} />
      </SheetContent>
    </Sheet>
  )
}

function isTraceShortcut(event: KeyboardEvent): boolean {
  return (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key === '.'
}

function useTraceShortcut(enabled: boolean, docked: boolean) {
  const toggleTrace = useLayoutStore((state) => state.toggleTrace)
  useEffect(() => {
    if (!enabled) {
      return
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (isTraceShortcut(event)) {
        event.preventDefault()
        toggleTrace(docked)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [enabled, docked, toggleTrace])
}

export function AppShell() {
  const sidebarDocked = useMediaQuery(DOCKED_SIDEBAR_QUERY)
  const traceDocked = useMediaQuery(DOCKED_TRACE_PANEL_QUERY)
  const onDocuments = useMatch('/documents') !== null
  const onSettings = useMatch('/settings') !== null
  const showsTrace = !onDocuments && !onSettings
  const traceOpen = useLayoutStore((state) => (traceDocked ? state.tracePanelOpen : state.traceDrawerOpen))
  const toggleTrace = useLayoutStore((state) => state.toggleTrace)
  const openSidebar = useLayoutStore((state) => state.setSidebarDrawerOpen)
  useTraceShortcut(showsTrace, traceDocked)

  return (
    <div className="flex h-dvh overflow-hidden text-foreground">
      <SidebarArea docked={sidebarDocked} />
      <main className="flex min-w-0 flex-1 flex-col">
        <TopBar
          showSidebarButton={!sidebarDocked}
          showTraceButton={showsTrace}
          traceOpen={traceOpen}
          onOpenSidebar={() => openSidebar(true)}
          onToggleTrace={() => toggleTrace(traceDocked)}
        />
        <div className="min-h-0 flex-1">
          <Outlet />
        </div>
      </main>
      {showsTrace && <TraceArea docked={traceDocked} />}
    </div>
  )
}
