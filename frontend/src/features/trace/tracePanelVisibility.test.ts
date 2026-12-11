import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { hideDockedTracePanel, revealDockedTracePanel } from '@/features/trace/useRunTrace'
import { useLayoutStore } from '@/stores/layoutStore'

function stubDocked(matches: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches, media: query, addEventListener: () => undefined, removeEventListener: () => undefined }))
}

beforeEach(() => {
  useLayoutStore.setState({ tracePanelOpen: false, traceDrawerOpen: false })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('trace panel visibility', () => {
  it('starts closed', () => {
    expect(useLayoutStore.getInitialState().tracePanelOpen).toBe(false)
  })

  it('opens the docked panel when a run starts on a wide screen', () => {
    stubDocked(true)
    revealDockedTracePanel()
    expect(useLayoutStore.getState().tracePanelOpen).toBe(true)
    expect(useLayoutStore.getState().traceDrawerOpen).toBe(false)
  })

  it('leaves the drawer closed on a narrow screen so the chat stays visible', () => {
    stubDocked(false)
    revealDockedTracePanel()
    expect(useLayoutStore.getState().tracePanelOpen).toBe(false)
    expect(useLayoutStore.getState().traceDrawerOpen).toBe(false)
  })

  it('closes the docked panel for a new chat', () => {
    useLayoutStore.setState({ tracePanelOpen: true })
    hideDockedTracePanel()
    expect(useLayoutStore.getState().tracePanelOpen).toBe(false)
  })
})
