import type { Citation } from '@/features/chat/chatApi'
import { CitationProvider, SourcesList, type OpenSource } from '@/features/chat/Citations'
import { MarkdownMessage } from '@/features/chat/MarkdownMessage'

export interface DisplayMessage {
  key: string
  role: 'user' | 'assistant' | 'system'
  content: string
  citations: Citation[]
}

function UserBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl bg-muted px-4 py-2 text-sm whitespace-pre-wrap">{content}</div>
    </div>
  )
}

interface AssistantMessageProps {
  content: string
  citations: Citation[]
  openSource: OpenSource
}

function AssistantMessage({ content, citations, openSource }: AssistantMessageProps) {
  return (
    <CitationProvider citations={citations} openSource={openSource}>
      <div>
        <MarkdownMessage content={content} />
        <SourcesList citations={citations} openSource={openSource} />
      </div>
    </CitationProvider>
  )
}

function TypingIndicator() {
  return (
    <div className="flex gap-1 py-2" aria-label="Waiting for the reply">
      <span className="size-1.5 animate-bounce rounded-full bg-muted-foreground [animation-delay:-0.3s]" />
      <span className="size-1.5 animate-bounce rounded-full bg-muted-foreground [animation-delay:-0.15s]" />
      <span className="size-1.5 animate-bounce rounded-full bg-muted-foreground" />
    </div>
  )
}

interface MessageListProps {
  messages: DisplayMessage[]
  isWaitingForFirstToken: boolean
  openSource: OpenSource
}

export function MessageList({ messages, isWaitingForFirstToken, openSource }: MessageListProps) {
  return (
    <div className="grid gap-6">
      {messages.map((message) =>
        message.role === 'user' ? (
          <UserBubble key={message.key} content={message.content} />
        ) : (
          <AssistantMessage
            key={message.key}
            content={message.content}
            citations={message.citations}
            openSource={openSource}
          />
        ),
      )}
      {isWaitingForFirstToken && <TypingIndicator />}
    </div>
  )
}
