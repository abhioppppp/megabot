import type { Thread } from '@/features/chat/chatApi'
import { useChatStreamStore } from '@/stores/chatStreamStore'

export const GROUP_HEADING_CLASS = 'px-2.5 pt-2 pb-1 text-2xs font-medium tracking-wide text-muted-foreground uppercase'

export interface ThreadActions {
  onNavigate?: () => void
  onRename: (thread: Thread, title: string) => void
  onTogglePin: (thread: Thread) => void
  onDelete: (thread: Thread) => void
}

export function useStreamingThreadId(): string | null {
  return useChatStreamStore((state) => (state.status === 'streaming' ? state.threadId : null))
}
