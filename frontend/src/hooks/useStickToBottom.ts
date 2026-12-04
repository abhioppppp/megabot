import { useCallback, useLayoutEffect, useRef, type RefObject } from 'react'

const BOTTOM_TOLERANCE_PX = 48

interface StickToBottom {
  containerRef: RefObject<HTMLDivElement | null>
  handleScroll: () => void
  stickToBottom: () => void
}

function isNearBottom(element: HTMLElement): boolean {
  return element.scrollHeight - element.scrollTop - element.clientHeight <= BOTTOM_TOLERANCE_PX
}

export function useStickToBottom(contentVersion: unknown): StickToBottom {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const shouldStick = useRef(true)

  const handleScroll = useCallback(() => {
    const container = containerRef.current
    if (container !== null) {
      shouldStick.current = isNearBottom(container)
    }
  }, [])

  const stickToBottom = useCallback(() => {
    shouldStick.current = true
    const container = containerRef.current
    if (container !== null) {
      container.scrollTop = container.scrollHeight
    }
  }, [])

  useLayoutEffect(() => {
    const container = containerRef.current
    if (container !== null && shouldStick.current) {
      container.scrollTop = container.scrollHeight
    }
  }, [contentVersion])

  return { containerRef, handleScroll, stickToBottom }
}
