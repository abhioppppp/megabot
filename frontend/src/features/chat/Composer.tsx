import { ArrowUp, Square } from 'lucide-react'
import { useLayoutEffect, useRef, type FormEvent, type KeyboardEvent } from 'react'

import { IconButton } from '@/components/kit/Button'
import type { RetrievalOptions } from '@/features/chat/chatApi'
import { ComposerControls } from '@/features/chat/DocumentScope'
import { useRetrievalOptions } from '@/features/chat/retrievalOptions'
import { QuotaHint } from '@/features/chat/QuotaHint'
import { COMPOSER_INPUT_ID } from '@/lib/domIds'
import { composerDraftKey, useComposerStore } from '@/stores/composerStore'

interface ComposerProps {
  threadId: string | undefined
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

export function Composer({ threadId, isStreaming, onSend, onStop }: ComposerProps) {
  const draftKey = composerDraftKey(threadId)
  const draft = useComposerStore((state) => state.drafts[draftKey] ?? '')
  const setStoredDraft = useComposerStore((state) => state.setDraft)
  const clearStoredDraft = useComposerStore((state) => state.clearDraft)
  const readRetrievalOptions = useRetrievalOptions()
  const textareaRef = useAutoGrow(draft)
  const canSend = !isStreaming && draft.trim() !== ''

  function submit() {
    if (!canSend) {
      return
    }
    onSend(draft, readRetrievalOptions())
    clearStoredDraft(draftKey)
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
      <QuotaHint />
      <div className="glass-strong flex items-end gap-2 rounded-2xl p-2 pl-4 shadow-float focus-within:border-violet-soft/60">
        <textarea
          ref={textareaRef}
          id={COMPOSER_INPUT_ID}
          value={draft}
          onChange={(event) => setStoredDraft(draftKey, event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isStreaming}
          placeholder={isStreaming ? 'Waiting for the reply…' : 'Ask about your documents, data or anything else'}
          aria-label="Message"
          rows={1}
          autoFocus
          className="max-h-[200px] min-h-9 flex-1 resize-none bg-transparent py-2 text-sm leading-relaxed outline-none placeholder:text-muted-foreground focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        />
        {isStreaming ? (
          <IconButton label="Stop the reply" icon={<Square className="fill-current" />} variant="outline" onClick={onStop} />
        ) : (
          <IconButton type="submit" label="Send message" shortcut={['Enter']} icon={<ArrowUp />} variant="primary" disabled={!canSend} />
        )}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ComposerControls disabled={isStreaming} />
        <span className="hidden text-2xs text-muted-foreground sm:inline">Enter to send · Shift+Enter for a new line</span>
      </div>
    </form>
  )
}
