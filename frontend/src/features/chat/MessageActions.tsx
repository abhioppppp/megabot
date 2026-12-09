import { useClipboard } from '@mantine/hooks'
import { Activity, Check, Copy, RotateCcw, ThumbsDown, ThumbsUp } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { Button, IconButton } from '@/components/kit/Button'
import type { MessageFeedback } from '@/features/chat/chatApi'
import { useMessageFeedback } from '@/features/chat/queries'
import { useViewTrace } from '@/features/trace/useRunTrace'
import { cn } from '@/lib/utils'

const COPIED_RESET_MS = 1500

interface ViewTraceButtonProps {
  threadId: string | undefined
  messageId: string | null
  runId: string | null
}

export function ViewTraceButton({ threadId, messageId, runId }: ViewTraceButtonProps) {
  const viewTrace = useViewTrace(threadId)
  const [failed, setFailed] = useState(false)
  if (messageId === null && runId === null) {
    return null
  }
  async function handleClick() {
    setFailed(false)
    try {
      await viewTrace(messageId, runId)
    } catch {
      setFailed(true)
    }
  }
  return (
    <span className="inline-flex items-center gap-2">
      <Button type="button" variant="ghost" size="xs" onClick={handleClick}>
        <Activity aria-hidden="true" />
        View trace
      </Button>
      {failed && <span className="text-xs text-destructive">Trace not available</span>}
    </span>
  )
}

function CopyAnswerButton({ content }: { content: string }) {
  const clipboard = useClipboard({ timeout: COPIED_RESET_MS })
  return (
    <IconButton
      label={clipboard.copied ? 'Copied' : 'Copy answer'}
      icon={clipboard.copied ? <Check /> : <Copy />}
      size="sm"
      onClick={() => clipboard.copy(content)}
    />
  )
}

interface FeedbackButtonsProps {
  threadId: string
  messageId: string
  feedback: MessageFeedback | null
}

const FEEDBACK_LABELS: Record<MessageFeedback, { label: string; pressedLabel: string }> = {
  up: { label: 'Good answer', pressedLabel: 'Marked as a good answer' },
  down: { label: 'Bad answer', pressedLabel: 'Marked as a bad answer' },
}

function FeedbackButtons({ threadId, messageId, feedback }: FeedbackButtonsProps) {
  const mutation = useMessageFeedback(threadId)

  function choose(value: MessageFeedback) {
    const next = feedback === value ? null : value
    mutation.mutate(
      { messageId, value: next },
      {
        onSuccess: () => {
          if (next === 'down') {
            toast.info('Thanks for the feedback', { description: 'This answer will not be reused for repeat questions.' })
          }
        },
        onError: (error) => toast.error('Could not save your feedback', { description: error.message }),
      },
    )
  }

  return (
    <span className="inline-flex items-center" role="group" aria-label="Rate this answer">
      {(['up', 'down'] as const).map((value) => {
        const pressed = feedback === value
        const Icon = value === 'up' ? ThumbsUp : ThumbsDown
        const labels = FEEDBACK_LABELS[value]
        return (
          <IconButton
            key={value}
            label={pressed ? labels.pressedLabel : labels.label}
            aria-pressed={pressed}
            icon={<Icon className={cn(pressed && 'fill-current')} />}
            size="sm"
            className={cn(pressed && (value === 'up' ? 'text-green' : 'text-destructive'))}
            onClick={() => choose(value)}
          />
        )
      })}
    </span>
  )
}

export interface MessageActionsProps {
  threadId: string | undefined
  messageId: string | null
  runId: string | null
  content: string
  feedback: MessageFeedback | null
  canRegenerate: boolean
  onRegenerate: () => void
}

export function MessageActions({ threadId, messageId, runId, content, feedback, canRegenerate, onRegenerate }: MessageActionsProps) {
  return (
    <div className="flex flex-wrap items-center gap-0.5 text-muted-foreground" aria-label="Answer actions" role="toolbar">
      {content !== '' && <CopyAnswerButton content={content} />}
      {canRegenerate && <IconButton label="Regenerate answer" icon={<RotateCcw />} size="sm" onClick={onRegenerate} />}
      {threadId !== undefined && messageId !== null && (
        <FeedbackButtons threadId={threadId} messageId={messageId} feedback={feedback} />
      )}
      <ViewTraceButton threadId={threadId} messageId={messageId} runId={runId} />
    </div>
  )
}
