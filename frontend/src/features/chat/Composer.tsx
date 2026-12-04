import { ArrowUp, Square } from 'lucide-react'
import { useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'

import { Button } from '@/components/ui/button'
import type { RetrievalOptions } from '@/features/chat/chatApi'
import { ComposerControls } from '@/features/chat/DocumentScope'
import { useRetrievalOptions } from '@/features/chat/retrievalOptions'

interface ComposerProps {
  isStreaming: boolean
  onSend: (content: string, options: RetrievalOptions) => void
  onStop: () => void
}

const MAX_TEXTAREA_HEIGHT_PX = 200

function shouldSubmitOnKey(event: KeyboardEvent<HTMLTextAreaElement>): boolean {
  return event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing
}

function useAutoGrow(value: string) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  useLayoutEffect(() => {
    const textarea = textareaRef.current
    if (textarea === null) {
      return
    }
    textarea.style.height = 'auto'
    textarea.style.height = `${Math.min(textarea.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`
  }, [value])
  return textareaRef
}

export function Composer({ isStreaming, onSend, onStop }: ComposerProps) {
  const [draft, setDraft] = useState('')
  const readRetrievalOptions = useRetrievalOptions()
  const textareaRef = useAutoGrow(draft)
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
      <div className="glass-strong flex items-end gap-2 rounded-2xl p-2 pl-4 shadow-[0_12px_40px_-12px_rgba(0,0,0,0.6)] focus-within:border-violet-soft/60">
        <textarea
          ref={textareaRef}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming}
          placeholder={isStreaming ? 'Waiting for the reply…' : 'Ask about your documents, data or anything else'}
          aria-label="Message"
          rows={1}
          autoFocus
          className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent py-2 text-sm leading-relaxed outline-none placeholder:text-muted-foreground focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        />
        {isStreaming ? (
          <Button type="button" size="icon" variant="outline" onClick={onStop} aria-label="Stop the reply" title="Stop">
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button
            type="submit"
            size="icon"
            disabled={!canSend}
            aria-label="Send message"
            title="Send (Enter)"
            className="aurora-gradient border-0 text-white shadow-[0_6px_20px_-6px_rgba(124,92,255,0.8)] hover:opacity-90"
          >
            <ArrowUp />
          </Button>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ComposerControls disabled={isStreaming} />
        <span className="hidden text-[0.7rem] text-muted-foreground sm:inline">Enter to send · Shift+Enter for a new line</span>
      </div>
    </form>
  )
}
