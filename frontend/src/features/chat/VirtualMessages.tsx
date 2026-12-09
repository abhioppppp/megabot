import { useRef, type RefObject } from 'react'

import type { DisplayMessage, RenderMessage } from '@/features/chat/MessageList'
import { useVirtualRows } from '@/hooks/useVirtualRows'

const MESSAGE_ESTIMATE_PX = 180

interface VirtualMessagesProps {
  messages: DisplayMessage[]
  scrollRef: RefObject<HTMLElement | null>
  renderMessage: RenderMessage
}

export default function VirtualMessages({ messages, scrollRef, renderMessage }: VirtualMessagesProps) {
  const listRef = useRef<HTMLDivElement>(null)
  const { virtualizer, offsetOf } = useVirtualRows({
    count: messages.length,
    estimateSize: MESSAGE_ESTIMATE_PX,
    scrollRef,
    listRef,
    getItemKey: (index) => messages[index]?.key ?? String(index),
    overscan: 4,
  })
  return (
    <div ref={listRef} className="relative w-full min-w-0" style={{ height: virtualizer.getTotalSize() }}>
      {virtualizer.getVirtualItems().map((item) => {
        const message = messages[item.index]
        return message === undefined ? null : (
          <div
            key={item.key}
            ref={virtualizer.measureElement}
            data-index={item.index}
            className="absolute top-0 left-0 grid w-full min-w-0 grid-cols-[minmax(0,1fr)] pb-6"
            style={{ transform: `translateY(${offsetOf(item.start)}px)` }}
          >
            {renderMessage(message, item.index)}
          </div>
        )
      })}
    </div>
  )
}
