import { describe, expect, it } from 'vitest'

import { revealedLength } from '@/hooks/useSmoothText'

describe('revealedLength', () => {
  it('never passes the target', () => {
    expect(revealedLength(95, 100, 1000)).toBe(100)
    expect(revealedLength(120, 100, 16)).toBe(100)
  })

  it('reveals at least one character per frame while behind', () => {
    expect(revealedLength(10, 11, 1)).toBe(11)
  })

  it('keeps a steady minimum pace for a small backlog', () => {
    expect(revealedLength(0, 20, 100)).toBe(12)
  })

  it('speeds up so a large backlog drains within a fraction of a second', () => {
    const afterOneFrame = revealedLength(0, 3000, 16)
    expect(afterOneFrame).toBeGreaterThan(100)
    let shown = 0
    for (let frame = 0; frame < 60 && shown < 3000; frame += 1) {
      shown = revealedLength(shown, 3000, 16)
    }
    expect(shown).toBeGreaterThan(2900)
  })
})
