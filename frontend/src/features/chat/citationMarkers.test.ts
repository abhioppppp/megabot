import { describe, expect, it } from 'vitest'

import { citationNumberFromHref, remarkCitationMarkers, splitCitationMarkers } from '@/features/chat/citationMarkers'

describe('splitCitationMarkers', () => {
  it('splits single and grouped markers', () => {
    expect(splitCitationMarkers('Paid in May [1]. Also [2, 3].')).toEqual([
      { kind: 'text', value: 'Paid in May' },
      { kind: 'cite', n: 1 },
      { kind: 'text', value: '. Also' },
      { kind: 'cite', n: 2 },
      { kind: 'cite', n: 3 },
      { kind: 'text', value: '.' },
    ])
  })

  it('leaves text without numeric markers alone', () => {
    expect(splitCitationMarkers('See [note] and [a1]')).toEqual([{ kind: 'text', value: 'See [note] and [a1]' }])
  })
})

describe('citationNumberFromHref', () => {
  it('reads only citation links', () => {
    expect(citationNumberFromHref('#cite-4')).toBe(4)
    expect(citationNumberFromHref('#cite-0')).toBeNull()
    expect(citationNumberFromHref('https://example.com')).toBeNull()
    expect(citationNumberFromHref(undefined)).toBeNull()
  })
})

describe('remarkCitationMarkers', () => {
  it('turns markers into links but skips code', () => {
    const tree = {
      type: 'root',
      children: [
        {
          type: 'paragraph',
          children: [
            { type: 'text', value: 'Answer [1] ' },
            { type: 'inlineCode', value: 'items[1]' },
          ],
        },
        { type: 'code', value: 'x[2]' },
      ],
    }

    remarkCitationMarkers()(tree)

    expect(tree.children[0]?.children).toEqual([
      { type: 'text', value: 'Answer' },
      { type: 'link', url: '#cite-1', children: [{ type: 'text', value: '1' }] },
      { type: 'text', value: ' ' },
      { type: 'inlineCode', value: 'items[1]' },
    ])
    expect(tree.children[1]).toEqual({ type: 'code', value: 'x[2]' })
  })
})
