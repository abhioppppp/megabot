import { useEffect, useRef, useState } from 'react'

import { REDUCED_MOTION_QUERY } from '@/lib/motion'
import { useMediaQuery } from '@/hooks/useMediaQuery'

const MIN_CHARS_PER_SECOND = 120
const CATCH_UP_SECONDS = 0.25

export function revealedLength(shown: number, target: number, elapsedMs: number): number {
  if (shown >= target) {
    return target
  }
  const backlog = target - shown
  const charsPerSecond = Math.max(MIN_CHARS_PER_SECOND, backlog / CATCH_UP_SECONDS)
  const step = Math.max(1, Math.round((charsPerSecond * elapsedMs) / 1000))
  return Math.min(target, shown + step)
}

export function useSmoothText(text: string, active: boolean): string {
  const reduceMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const animate = active && !reduceMotion
  const [shownLength, setShownLength] = useState(animate ? 0 : text.length)
  const shownRef = useRef(shownLength)
  const targetRef = useRef(text.length)

  useEffect(() => {
    targetRef.current = text.length
  }, [text.length])

  useEffect(() => {
    if (!animate) {
      return
    }
    let frame = 0
    let previous = performance.now()
    function tick(now: number) {
      const target = targetRef.current
      const shown = Math.min(shownRef.current, target)
      const next = revealedLength(shown, target, now - previous)
      previous = now
      if (next !== shownRef.current) {
        shownRef.current = next
        setShownLength(next)
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [animate])

  if (!animate) {
    return text
  }
  return text.slice(0, Math.min(shownLength, text.length))
}
