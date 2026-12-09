import { useMemo, useRef, type RefObject } from 'react'

import { flattenGroups, type ThreadGroup } from '@/features/threads/threadGroups'
import { ThreadItem } from '@/features/threads/ThreadItem'
import { GROUP_HEADING_CLASS, useStreamingThreadId, type ThreadActions } from '@/features/threads/threadListShared'
import { useVirtualRows } from '@/hooks/useVirtualRows'

const THREAD_ROW_ESTIMATE_PX = 38

interface VirtualThreadRowsProps {
  groups: ThreadGroup[]
  actions: ThreadActions
  scrollRef: RefObject<HTMLElement | null>
}

export default function VirtualThreadRows({ groups, actions, scrollRef }: VirtualThreadRowsProps) {
  const streamingThreadId = useStreamingThreadId()
  const rows = useMemo(() => flattenGroups(groups), [groups])
  const listRef = useRef<HTMLUListElement>(null)
  const { virtualizer, offsetOf } = useVirtualRows({
    count: rows.length,
    estimateSize: THREAD_ROW_ESTIMATE_PX,
    scrollRef,
    listRef,
    getItemKey: (index) => rows[index]?.key ?? String(index),
  })
  return (
    <ul ref={listRef} aria-label="All chats" className="relative w-full" style={{ height: virtualizer.getTotalSize() }}>
      {virtualizer.getVirtualItems().map((item) => {
        const row = rows[item.index]
        if (row === undefined) {
          return null
        }
        const rowProps = {
          ref: virtualizer.measureElement,
          'data-index': item.index,
          className: 'absolute top-0 left-0 w-full pb-0.5',
          style: { transform: `translateY(${offsetOf(item.start)}px)` },
        }
        if (row.kind === 'heading') {
          return (
            <li key={item.key} {...rowProps}>
              <h3 className={GROUP_HEADING_CLASS}>{row.label}</h3>
            </li>
          )
        }
        return (
          <ThreadItem
            key={item.key}
            thread={row.thread}
            isBusy={row.thread.id === streamingThreadId}
            rowProps={rowProps}
            {...actions}
          />
        )
      })}
    </ul>
  )
}
