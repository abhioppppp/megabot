import { createContext, useContext } from 'react'

import type { Citation } from '@/features/chat/chatApi'

export type OpenSource = (citation: Citation) => void

export interface CitationContextValue {
  citations: Citation[]
  openSource: OpenSource
}

export const CitationContext = createContext<CitationContextValue | null>(null)

export function useCitations(): CitationContextValue | null {
  return useContext(CitationContext)
}
