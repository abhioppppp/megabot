import type { ReactNode } from 'react'

import { CitationContext, type CitationContextValue } from '@/features/chat/citationContext'

export type { OpenSource } from '@/features/chat/citationContext'

export function CitationProvider({
  citations,
  openSource,
  children,
}: CitationContextValue & { children: ReactNode }) {
  return <CitationContext value={{ citations, openSource }}>{children}</CitationContext>
}
