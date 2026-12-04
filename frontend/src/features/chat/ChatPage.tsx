import { useParams } from 'react-router'

import { ChatView } from '@/features/chat/ChatView'

export function ChatPage() {
  const { threadId } = useParams()
  return <ChatView key={threadId ?? 'new'} threadId={threadId} />
}
