import { ArrowUp, Square } from 'lucide-react'
import { useState, type FormEvent, type KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import type { RetrievalOptions } from '@/features/chat/chatApi'
import { DocumentControls } from '@/features/chat/DocumentScope'
import { useRetrievalOptions } from '@/features/chat/retrievalOptions'

interface ComposerProps {
  isStreaming: boolean
  onSend: (content: string, options: RetrievalOptions) => void
  onStop: () => void
}

function shouldSubmitOnKey(event: KeyboardEvent<HTMLTextAreaElement>): boolean {
  return event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing
}

export function Composer({ isStreaming, onSend, onStop }: ComposerProps) {
  const [draft, setDraft] = useState('')
  const readRetrievalOptions = useRetrievalOptions()
  const canSend = !isStreaming && draft.trim() !== ''

  function submit() {
    if (!canSend) {
      return
    }
    onSend(draft, readRetrievalOptions())
    setDraft('')
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    submit()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (shouldSubmitOnKey(event)) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <form onSubmit={handleSubmit} className="mx-auto grid w-full max-w-3xl gap-2">
      <div className="relative">
        <Textarea
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming}
          placeholder={isStreaming ? 'Waiting for the reply…' : 'Message Megabot'}
          aria-label="Message"
          rows={1}
          autoFocus
          className="max-h-48 resize-none pr-12"
        />
        <div className="absolute right-2 bottom-2">
          {isStreaming ? (
            <Button type="button" size="icon-sm" variant="outline" onClick={onStop} aria-label="Stop" title="Stop">
              <Square className="fill-current" />
            </Button>
          ) : (
            <Button type="submit" size="icon-sm" disabled={!canSend} aria-label="Send" title="Send">
              <ArrowUp />
            </Button>
          )}
        </div>
      </div>
      <DocumentControls disabled={isStreaming} />
    </form>
  )
}
