import { ArrowUp, Square } from 'lucide-react'
import { useState, type FormEvent, type KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

interface ComposerProps {
  isStreaming: boolean
  onSend: (content: string) => void
  onStop: () => void
}

function shouldSubmitOnKey(event: KeyboardEvent<HTMLTextAreaElement>): boolean {
  return event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing
}

export function Composer({ isStreaming, onSend, onStop }: ComposerProps) {
  const [draft, setDraft] = useState('')
  const canSend = !isStreaming && draft.trim() !== ''

  function submit() {
    if (!canSend) {
      return
    }
    onSend(draft)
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
    <form onSubmit={handleSubmit} className="relative mx-auto w-full max-w-3xl">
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
    </form>
  )
}
