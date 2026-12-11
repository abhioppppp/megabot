import { create } from 'zustand'

interface LayoutState {
  tracePanelOpen: boolean
  traceDrawerOpen: boolean
  sidebarDrawerOpen: boolean
  paletteOpen: boolean
  shortcutsOpen: boolean
  documentsSheetOpen: boolean
  threadSearchFocusRequested: boolean
  setTracePanelOpen: (open: boolean) => void
  setTraceDrawerOpen: (open: boolean) => void
  setSidebarDrawerOpen: (open: boolean) => void
  toggleTrace: (docked: boolean) => void
  setPaletteOpen: (open: boolean) => void
  togglePalette: () => void
  setShortcutsOpen: (open: boolean) => void
  setDocumentsSheetOpen: (open: boolean) => void
  requestThreadSearchFocus: () => void
  consumeThreadSearchFocus: () => void
}

export const useLayoutStore = create<LayoutState>()((set) => ({
  tracePanelOpen: false,
  traceDrawerOpen: false,
  sidebarDrawerOpen: false,
  paletteOpen: false,
  shortcutsOpen: false,
  documentsSheetOpen: false,
  threadSearchFocusRequested: false,
  setTracePanelOpen: (open) => set({ tracePanelOpen: open }),
  setTraceDrawerOpen: (open) => set({ traceDrawerOpen: open }),
  setSidebarDrawerOpen: (open) => set({ sidebarDrawerOpen: open }),
  toggleTrace: (docked) =>
    set((state) =>
      docked ? { tracePanelOpen: !state.tracePanelOpen } : { traceDrawerOpen: !state.traceDrawerOpen },
    ),
  setPaletteOpen: (open) => set({ paletteOpen: open }),
  togglePalette: () => set((state) => ({ paletteOpen: !state.paletteOpen, shortcutsOpen: false })),
  setShortcutsOpen: (open) => set({ shortcutsOpen: open }),
  setDocumentsSheetOpen: (open) => set({ documentsSheetOpen: open }),
  requestThreadSearchFocus: () => set({ threadSearchFocusRequested: true }),
  consumeThreadSearchFocus: () => set({ threadSearchFocusRequested: false }),
}))
