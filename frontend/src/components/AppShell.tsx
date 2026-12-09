import { lazy, Suspense, useEffect } from 'react'
import { Outlet, useLocation } from 'react-router'

import { ErrorBoundary } from '@/components/ErrorBoundary'
import { Sidebar } from '@/components/layout/Sidebar'
import { TopBar } from '@/components/layout/TopBar'
import { SkeletonText } from '@/components/kit/Skeleton'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { LazyDocumentsSheet } from '@/features/documents/LazyDocumentsSheet'
import { LazyCommandPalette, LazyShortcutsDialog } from '@/features/shell/LazyShellDialogs'
import { useGlobalShortcuts } from '@/features/shell/useGlobalShortcuts'
import { useQuotaWarnings } from '@/features/shell/useQuotaWarnings'
import { useShellCommands } from '@/features/shell/useShellCommands'
import { useLayoutStore } from '@/stores/layoutStore'

const TracePanel = lazy(() => import('@/features/trace/TracePanel').then((module) => ({ default: module.TracePanel })))

function LazyTracePanel({ onClose }: { onClose: () => void }) {
  return (
    <Suspense fallback={<SkeletonText lines={6} className="p-4" />}>
      <TracePanel onClose={onClose} />
    </Suspense>
  )
}

const DRAWER_SURFACE = 'border-glass-border bg-[#0d1018]/95 p-0 backdrop-blur-xl'

function keepEscapeInTextFields(event: KeyboardEvent) {
  if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) {
    event.preventDefault()
  }
}

function useCloseDrawerWhenDocked(docked: boolean, close: (open: boolean) => void) {
  useEffect(() => {
    if (docked) {
      close(false)
    }
  }, [docked, close])
}

function SidebarArea({ docked }: { docked: boolean }) {
  const open = useLayoutStore((state) => state.sidebarDrawerOpen)
  const setOpen = useLayoutStore((state) => state.setSidebarDrawerOpen)
  useCloseDrawerWhenDocked(docked, setOpen)
  if (docked) {
    return (
      <aside className="w-[272px] shrink-0 border-r border-glass-border bg-sidebar backdrop-blur-[20px]">
        <Sidebar />
      </aside>
    )
  }
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent
        side="left"
        showCloseButton={false}
        className={`${DRAWER_SURFACE} w-[min(300px,88vw)] sm:max-w-[300px]`}
        onEscapeKeyDown={keepEscapeInTextFields}
      >
        <SheetTitle className="sr-only">Navigation</SheetTitle>
        <Sidebar onNavigate={() => setOpen(false)} onClose={() => setOpen(false)} />
      </SheetContent>
    </Sheet>
  )
}

function TraceArea({ docked }: { docked: boolean }) {
  const panelOpen = useLayoutStore((state) => state.tracePanelOpen)
  const drawerOpen = useLayoutStore((state) => state.traceDrawerOpen)
  const setPanelOpen = useLayoutStore((state) => state.setTracePanelOpen)
  const setDrawerOpen = useLayoutStore((state) => state.setTraceDrawerOpen)
  useCloseDrawerWhenDocked(docked, setDrawerOpen)
  if (docked) {
    return panelOpen ? (
      <aside className="w-[440px] shrink-0 border-l border-trace-border">
        <LazyTracePanel onClose={() => setPanelOpen(false)} />
      </aside>
    ) : null
  }
  return (
    <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
      <SheetContent
        side="right"
        showCloseButton={false}
        className={`${DRAWER_SURFACE} w-full max-w-[min(440px,100vw)] sm:max-w-[440px]`}
      >
        <SheetTitle className="sr-only">Reasoning trace</SheetTitle>
        <LazyTracePanel onClose={() => setDrawerOpen(false)} />
      </SheetContent>
    </Sheet>
  )
}

export function AppShell() {
  const commands = useShellCommands()
  const { layout } = commands
  const { pathname } = useLocation()
  const openSidebar = useLayoutStore((state) => state.setSidebarDrawerOpen)
  useGlobalShortcuts(commands)
  useQuotaWarnings()

  return (
    <div className="flex h-dvh overflow-hidden text-foreground">
      <SidebarArea docked={layout.sidebarDocked} />
      <main className="flex min-w-0 flex-1 flex-col">
        <TopBar
          showSidebarButton={!layout.sidebarDocked}
          showTraceButton={layout.showsTrace}
          traceOpen={layout.traceOpen}
          onOpenSidebar={() => openSidebar(true)}
          onOpenPalette={commands.togglePalette}
          onToggleTrace={commands.toggleTrace}
        />
        <div className="min-h-0 flex-1">
          <ErrorBoundary variant="region" resetKey={pathname}>
            <Outlet />
          </ErrorBoundary>
        </div>
      </main>
      {layout.showsTrace && <TraceArea docked={layout.traceDocked} />}
      <LazyCommandPalette commands={commands} />
      <LazyDocumentsSheet />
      <LazyShortcutsDialog />
    </div>
  )
}
