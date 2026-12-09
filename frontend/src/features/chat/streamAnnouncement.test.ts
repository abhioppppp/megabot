import { describe, expect, it } from 'vitest'

import { ANNOUNCED_CHARACTERS, plainText, streamAnnouncement } from '@/features/chat/streamAnnouncement'

describe('streamAnnouncement', () => {
  it('announces the start, then the finished answer once, without markdown noise', () => {
    expect(streamAnnouncement('idle', '', false)).toBe('')
    expect(streamAnnouncement('streaming', 'partial', false)).toBe('Writing the answer.')
    expect(streamAnnouncement('finished', '**Revenue** rose in `Q3` [1].', false)).toBe('Answer ready. Revenue rose in Q3.')
    expect(streamAnnouncement('finished', '', false)).toBe('The answer is ready.')
  })

  it('stays quiet when the error banner speaks instead', () => {
    expect(streamAnnouncement('finished', 'partial text', true)).toBe('')
  })

  it('clips long answers', () => {
    const announced = streamAnnouncement('finished', 'word '.repeat(400), false)
    expect(announced.length).toBeLessThan(ANNOUNCED_CHARACTERS + 20)
    expect(announced.endsWith('…')).toBe(true)
  })

  it('keeps link text but drops link targets', () => {
    expect(plainText('See [the guide](https://example.com/guide) now')).toBe('See the guide now')
  })
})
