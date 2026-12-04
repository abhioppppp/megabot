import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface LayoutState {
  tracePanelOpen: boolean
  traceDrawerOpen: boolean
  sidebarDrawerOpen: boolean
  setTracePanelOpen: (open: boolean) => void
  setTraceDrawerOpen: (open: boolean) => void
  setSidebarDrawerOpen: (open: boolean) => void
  toggleTrace: (docked: boolean) => void
}

export const LAYOUT_STORAGE_KEY = 'megabot-layout'

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      tracePanelOpen: true,
      traceDrawerOpen: false,
      sidebarDrawerOpen: false,
      setTracePanelOpen: (open) => set({ tracePanelOpen: open }),
      setTraceDrawerOpen: (open) => set({ traceDrawerOpen: open }),
      setSidebarDrawerOpen: (open) => set({ sidebarDrawerOpen: open }),
      toggleTrace: (docked) =>
        set((state) =>
          docked ? { tracePanelOpen: !state.tracePanelOpen } : { traceDrawerOpen: !state.traceDrawerOpen },
        ),
    }),
    {
      name: LAYOUT_STORAGE_KEY,
      partialize: (state) => ({ tracePanelOpen: state.tracePanelOpen }),
    },
  ),
)
