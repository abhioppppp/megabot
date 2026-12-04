import { MarkdownMessage } from '@/features/chat/MarkdownMessage'

export interface DisplayMessage {
  key: string
  role: 'user' | 'assistant' | 'system'
  content: string
}

function UserBubble({ content }: { content: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl bg-muted px-4 py-2 text-sm whitespace-pre-wrap">{content}</div>
    </div>
  )
}

function AssistantMessage({ content }: { content: string }) {
  return <MarkdownMessage content={content} />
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
}

export function MessageList({ messages, isWaitingForFirstToken }: MessageListProps) {
  return (
    <div className="grid gap-6">
      {messages.map((message) =>
        message.role === 'user' ? (
          <UserBubble key={message.key} content={message.content} />
        ) : (
          <AssistantMessage key={message.key} content={message.content} />
        ),
      )}
      {isWaitingForFirstToken && <TypingIndicator />}
    </div>
  )
}
