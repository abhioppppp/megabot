import { useMatch, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { MODE_OPTIONS } from '@/features/chat/modeOptions'
import { ACCEPT_ATTRIBUTE, useDocumentUploads } from '@/features/documents/useDocumentUploads'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { DOCKED_SIDEBAR_QUERY, DOCKED_TRACE_PANEL_QUERY } from '@/lib/breakpoints'
import { focusComposerSoon } from '@/lib/domIds'
import { openFilePicker } from '@/lib/filePicker'
import { useChatOptionsStore, type ChatMode } from '@/stores/chatOptionsStore'
import { useLayoutStore } from '@/stores/layoutStore'

export interface ShellLayout {
  sidebarDocked: boolean
  traceDocked: boolean
  showsTrace: boolean
  traceOpen: boolean
}

export function useShellLayout(): ShellLayout {
  const sidebarDocked = useMediaQuery(DOCKED_SIDEBAR_QUERY)
  const traceDocked = useMediaQuery(DOCKED_TRACE_PANEL_QUERY)
  const onDocuments = useMatch('/documents') !== null
  const onSettings = useMatch('/settings') !== null
  const traceOpen = useLayoutStore((state) => (traceDocked ? state.tracePanelOpen : state.traceDrawerOpen))
  return { sidebarDocked, traceDocked, showsTrace: !onDocuments && !onSettings, traceOpen }
}

const MODE_TOAST_ID = 'answer-mode'

function announceMode(mode: ChatMode) {
  const option = MODE_OPTIONS.find((item) => item.value === mode)
  if (option !== undefined) {
    toast.info(`Answer mode: ${option.name}`, { id: MODE_TOAST_ID, description: option.hint, duration: 2000 })
  }
}

export function useShellCommands() {
  const navigate = useNavigate()
  const layout = useShellLayout()
  const onChatPage = layout.showsTrace
  const toggleTraceArea = useLayoutStore((state) => state.toggleTrace)
  const setSidebarDrawerOpen = useLayoutStore((state) => state.setSidebarDrawerOpen)
  const setPaletteOpen = useLayoutStore((state) => state.setPaletteOpen)
  const togglePalette = useLayoutStore((state) => state.togglePalette)
  const setShortcutsOpen = useLayoutStore((state) => state.setShortcutsOpen)
  const requestThreadSearchFocus = useLayoutStore((state) => state.requestThreadSearchFocus)
  const setChatMode = useChatOptionsStore((state) => state.setMode)
  const { upload, isUploading } = useDocumentUploads()

  function go(path: string) {
    setSidebarDrawerOpen(false)
    navigate(path)
  }

  return {
    layout,
    isUploading,
    togglePalette,
    openShortcuts: () => {
      setPaletteOpen(false)
      setShortcutsOpen(true)
    },
    newChat: () => {
      go('/')
      focusComposerSoon()
    },
    openThread: (threadId: string) => go(`/c/${threadId}`),
    openDocuments: () => go('/documents'),
    openDocument: (documentId: string) => go(`/documents?doc=${encodeURIComponent(documentId)}`),
    openSettings: () => go('/settings'),
    toggleTrace: () => {
      if (onChatPage) {
        toggleTraceArea(layout.traceDocked)
      }
    },
    searchChats: () => {
      if (!layout.sidebarDocked) {
        setSidebarDrawerOpen(true)
      }
      requestThreadSearchFocus()
    },
    focusComposer: () => {
      if (!onChatPage) {
        go('/')
      }
      focusComposerSoon()
    },
    setMode: (mode: ChatMode) => {
      setChatMode(mode)
      announceMode(mode)
    },
    uploadDocuments: () => openFilePicker({ accept: ACCEPT_ATTRIBUTE, multiple: true }, upload),
  }
}

export type ShellCommands = ReturnType<typeof useShellCommands>
