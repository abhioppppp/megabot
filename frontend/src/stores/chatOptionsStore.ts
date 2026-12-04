import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface ChatOptionsState {
  useDocuments: boolean
  scopedDocumentIds: string[]
  setUseDocuments: (useDocuments: boolean) => void
  toggleScopedDocument: (documentId: string) => void
  clearScope: () => void
}

export const useChatOptionsStore = create<ChatOptionsState>()(
  persist(
    (set) => ({
      useDocuments: false,
      scopedDocumentIds: [],
      setUseDocuments: (useDocuments) => set({ useDocuments }),
      toggleScopedDocument: (documentId) =>
        set((state) => ({
          scopedDocumentIds: state.scopedDocumentIds.includes(documentId)
            ? state.scopedDocumentIds.filter((id) => id !== documentId)
            : [...state.scopedDocumentIds, documentId],
        })),
      clearScope: () => set({ scopedDocumentIds: [] }),
    }),
    { name: 'megabot-chat-options' },
  ),
)
