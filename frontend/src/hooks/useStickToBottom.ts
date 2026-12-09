import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'

const BOTTOM_TOLERANCE_PX = 48

interface StickToBottom<Content extends HTMLElement> {
  containerRef: RefObject<HTMLDivElement | null>
  contentRef: RefObject<Content | null>
  handleScroll: () => void
  stickToBottom: (smooth?: boolean) => void
  atBottom: boolean
}

export function distanceFromBottom(element: Pick<HTMLElement, 'scrollHeight' | 'scrollTop' | 'clientHeight'>): number {
  return element.scrollHeight - element.scrollTop - element.clientHeight
}

function scrollToEnd(container: HTMLElement, smooth: boolean) {
  container.scrollTo({ top: container.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
}

export function useStickToBottom<Content extends HTMLElement = HTMLDivElement>(): StickToBottom<Content> {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const contentRef = useRef<Content | null>(null)
  const shouldStick = useRef(true)
  const [atBottom, setAtBottom] = useState(true)

  const handleScroll = useCallback(() => {
    const container = containerRef.current
    if (container === null) {
      return
    }
    const near = distanceFromBottom(container) <= BOTTOM_TOLERANCE_PX
    shouldStick.current = near
    setAtBottom(near)
  }, [])

  const stickToBottom = useCallback((smooth: boolean = false) => {
    shouldStick.current = true
    setAtBottom(true)
    const container = containerRef.current
    if (container !== null) {
      scrollToEnd(container, smooth)
    }
  }, [])

  useEffect(() => {
    const container = containerRef.current
    const content = contentRef.current
    if (container === null || content === null) {
      return
    }
    const observer = new ResizeObserver(() => {
      if (shouldStick.current) {
        scrollToEnd(container, false)
      }
    })
    observer.observe(content)
    scrollToEnd(container, false)
    return () => observer.disconnect()
  }, [])

  return { containerRef, contentRef, handleScroll, stickToBottom, atBottom }
}
