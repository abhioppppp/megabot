import { create } from 'zustand'

export type UploadPhase = 'invalid' | 'waiting' | 'uploading' | 'failed' | 'created' | 'duplicate' | 'rejected'

export interface UploadEntry {
  id: string
  sequence: number
  file: File
  filename: string
  size: number
  phase: UploadPhase
  progress: number
  message: string | null
  documentId: string | null
}

export type UploadPatch = Partial<Omit<UploadEntry, 'id' | 'sequence' | 'file'>>

interface UploadState {
  entries: UploadEntry[]
  add: (entries: UploadEntry[]) => void
  update: (id: string, patch: UploadPatch) => void
  remove: (id: string) => void
  clearSettled: () => void
}

const BUSY_PHASES: ReadonlySet<UploadPhase> = new Set(['waiting', 'uploading'])

export function isUploadBusy(entry: Pick<UploadEntry, 'phase'>): boolean {
  return BUSY_PHASES.has(entry.phase)
}

export const useUploadStore = create<UploadState>()((set) => ({
  entries: [],
  add: (entries) => set((state) => ({ entries: [...entries, ...state.entries] })),
  update: (id, patch) =>
    set((state) => ({ entries: state.entries.map((entry) => (entry.id === id ? { ...entry, ...patch } : entry)) })),
  remove: (id) => set((state) => ({ entries: state.entries.filter((entry) => entry.id !== id) })),
  clearSettled: () => set((state) => ({ entries: state.entries.filter(isUploadBusy) })),
}))
