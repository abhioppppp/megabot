import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ChatMode = 'chat' | 'documents' | 'data'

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

const CHAT_MODES: readonly ChatMode[] = ['chat', 'documents', 'data']

function isChatMode(value: unknown): value is ChatMode {
  return typeof value === 'string' && (CHAT_MODES as readonly string[]).includes(value)
}

export function migrateChatOptions(persisted: unknown): PersistedOptions {
  const stored = (persisted ?? {}) as Record<string, unknown>
  const scoped = Array.isArray(stored.scopedDocumentIds)
    ? stored.scopedDocumentIds.filter((id): id is string => typeof id === 'string')
    : []
  if (isChatMode(stored.mode)) {
    return { mode: stored.mode, scopedDocumentIds: scoped }
  }
  return { mode: stored.useDocuments === true ? 'documents' : 'chat', scopedDocumentIds: scoped }
}

export const useChatOptionsStore = create<ChatOptionsState>()(
  persist(
    (set) => ({
      mode: 'chat',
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
      version: 1,
      migrate: migrateChatOptions,
      partialize: (state): PersistedOptions => ({ mode: state.mode, scopedDocumentIds: state.scopedDocumentIds }),
    },
  ),
)
