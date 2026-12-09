import { create } from 'zustand'

const NEW_CHAT_KEY = 'new'

interface ComposerState {
  drafts: Record<string, string>
  setDraft: (key: string, text: string) => void
  clearDraft: (key: string) => void
}

export function composerDraftKey(threadId: string | undefined): string {
  return threadId ?? NEW_CHAT_KEY
}

function withoutKey(drafts: Record<string, string>, key: string): Record<string, string> {
  return Object.fromEntries(Object.entries(drafts).filter(([draftKey]) => draftKey !== key))
}

export const useComposerStore = create<ComposerState>()((set) => ({
  drafts: {},
  setDraft: (key, text) =>
    set((state) => ({ drafts: text === '' ? withoutKey(state.drafts, key) : { ...state.drafts, [key]: text } })),
  clearDraft: (key) => set((state) => ({ drafts: withoutKey(state.drafts, key) })),
}))
