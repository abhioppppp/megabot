import { useVirtualizer, type Virtualizer } from '@tanstack/react-virtual'
import { useEffect, useState, type RefObject } from 'react'

interface VirtualRowsOptions {
  count: number
  estimateSize: number
  scrollRef: RefObject<HTMLElement | null>
  listRef: RefObject<HTMLElement | null>
  getItemKey: (index: number) => string
  overscan?: number
}

export interface VirtualRows {
  virtualizer: Virtualizer<HTMLElement, Element>
  offsetOf: (start: number) => number
}

function offsetWithin(list: HTMLElement, scroller: HTMLElement): number {
  return list.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop
}

export function useVirtualRows({ count, estimateSize, scrollRef, listRef, getItemKey, overscan = 8 }: VirtualRowsOptions): VirtualRows {
  const [scrollMargin, setScrollMargin] = useState(0)
  const [, setScrollerAttached] = useState(false)

  useEffect(() => {
    const list = listRef.current
    const scroller = scrollRef.current
    if (list === null || scroller === null) {
      return
    }
    setScrollerAttached(true)
    const measured = offsetWithin(list, scroller)
    setScrollMargin((current) => (Math.abs(current - measured) < 1 ? current : measured))
  }, [count, listRef, scrollRef])

  const virtualizer = useVirtualizer<HTMLElement, Element>({
    count,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => estimateSize,
    overscan,
    scrollMargin,
    getItemKey,
  })

  return { virtualizer, offsetOf: (start) => start - scrollMargin }
}
