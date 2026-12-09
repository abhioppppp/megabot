import { lazy, memo, Suspense } from 'react'

import { loadMarkdownRenderer } from '@/features/chat/answerChunks'
import { plainText } from '@/features/chat/streamAnnouncement'
import { cn } from '@/lib/utils'

export interface MarkdownMessageProps {
  content: string
  streaming?: boolean
}

const MarkdownRenderer = lazy(loadMarkdownRenderer)

function PlainTextMessage({ content, streaming = false }: MarkdownMessageProps) {
  return (
    <div className={cn('markdown', streaming && 'markdown-streaming')}>
      <p>{plainText(content)}</p>
    </div>
  )
}

export const MarkdownMessage = memo(function MarkdownMessage({ content, streaming = false }: MarkdownMessageProps) {
  return (
    <Suspense fallback={<PlainTextMessage content={content} streaming={streaming} />}>
      <MarkdownRenderer content={content} streaming={streaming} />
    </Suspense>
  )
})
