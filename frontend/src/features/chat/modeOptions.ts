import { Database, FileSearch, MessageSquare, Sparkles, Wrench, type LucideIcon } from 'lucide-react'

import type { ChatMode } from '@/stores/chatOptionsStore'

export interface ModeOption {
  value: ChatMode
  label: string
  name: string
  hint: string
  icon: LucideIcon
  tone: string
}

export const MODE_OPTIONS: readonly ModeOption[] = [
  { value: 'auto', label: 'Auto', name: 'Auto', hint: 'GenWorxBot decides how to answer', icon: Sparkles, tone: 'text-violet-soft' },
  { value: 'chat', label: 'Chat', name: 'Chat only', hint: 'Answer without your files', icon: MessageSquare, tone: 'text-route-chat' },
  { value: 'documents', label: 'Docs', name: 'Documents', hint: 'Answer from your documents with citations', icon: FileSearch, tone: 'text-route-documents' },
  { value: 'data', label: 'Data', name: 'Data', hint: 'Query your tables with SQL', icon: Database, tone: 'text-route-data' },
  { value: 'tools', label: 'Tools', name: 'Tools', hint: 'Use one of the available tools', icon: Wrench, tone: 'text-route-tool' },
]
