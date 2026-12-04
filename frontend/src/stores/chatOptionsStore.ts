import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ChatMode = 'auto' | 'chat' | 'documents' | 'data' | 'tools'

interface ChatOptionsState {
  mode: ChatMode
  scopedDocumentIds: string[]
  setMode: (mode: ChatMode) => void
  toggleScopedDocument: (documentId: string) => void
  clearScope: () => void
}

interface PersistedOptions {
  mode: ChatMode
  scopedDocumentIds: string[]
}

const CHAT_MODES: readonly ChatMode[] = ['auto', 'chat', 'documents', 'data', 'tools']
const AUTO_DEFAULT_VERSION = 2

function isChatMode(value: unknown): value is ChatMode {
  return typeof value === 'string' && (CHAT_MODES as readonly string[]).includes(value)
}

function legacyMode(stored: Record<string, unknown>): ChatMode {
  if (isChatMode(stored.mode) && stored.mode !== 'chat') {
    return stored.mode
  }
  return stored.useDocuments === true ? 'documents' : 'auto'
}

export function migrateChatOptions(persisted: unknown, version: number): PersistedOptions {
  const stored = (persisted ?? {}) as Record<string, unknown>
  const scoped = Array.isArray(stored.scopedDocumentIds)
    ? stored.scopedDocumentIds.filter((id): id is string => typeof id === 'string')
    : []
  if (version >= AUTO_DEFAULT_VERSION && isChatMode(stored.mode)) {
    return { mode: stored.mode, scopedDocumentIds: scoped }
  }
  return { mode: legacyMode(stored), scopedDocumentIds: scoped }
}

export const useChatOptionsStore = create<ChatOptionsState>()(
  persist(
    (set) => ({
      mode: 'auto',
      scopedDocumentIds: [],
      setMode: (mode) => set({ mode }),
      toggleScopedDocument: (documentId) =>
        set((state) => ({
          scopedDocumentIds: state.scopedDocumentIds.includes(documentId)
            ? state.scopedDocumentIds.filter((id) => id !== documentId)
            : [...state.scopedDocumentIds, documentId],
        })),
      clearScope: () => set({ scopedDocumentIds: [] }),
    }),
    {
      name: 'megabot-chat-options',
      version: AUTO_DEFAULT_VERSION,
      migrate: migrateChatOptions,
      partialize: (state): PersistedOptions => ({ mode: state.mode, scopedDocumentIds: state.scopedDocumentIds }),
    },
  ),
)
