import { describe, expect, it } from 'vitest'

import type { Thread } from '@/features/chat/chatApi'
import { dateGroupFor, filterThreads, flattenGroups, groupThreads } from '@/features/threads/threadGroups'

const NOW = new Date(2026, 11, 8, 10, 30)

function localIso(year: number, month: number, day: number, hour: number = 12): string {
  return new Date(year, month, day, hour).toISOString()
}

function thread(id: string, title: string, createdAt: string, pinnedAt: string | null = null): Thread {
  return { id, title, created_at: createdAt, pinned_at: pinnedAt }
}

describe('dateGroupFor', () => {
  it('puts anything since local midnight in today', () => {
    expect(dateGroupFor(localIso(2026, 11, 8, 0), NOW)).toBe('today')
  })

  it('puts the previous local day in yesterday', () => {
    expect(dateGroupFor(localIso(2026, 11, 7, 23), NOW)).toBe('yesterday')
    expect(dateGroupFor(localIso(2026, 11, 7, 0), NOW)).toBe('yesterday')
  })

  it('puts older threads and unreadable dates in earlier', () => {
    expect(dateGroupFor(localIso(2026, 11, 6, 23), NOW)).toBe('earlier')
    expect(dateGroupFor('not a date', NOW)).toBe('earlier')
  })

  it('handles the first day of a month', () => {
    const firstOfMonth = new Date(2026, 11, 1, 9)
    expect(dateGroupFor(localIso(2026, 10, 30, 18), firstOfMonth)).toBe('yesterday')
  })
})

describe('groupThreads', () => {
  it('returns only non-empty groups in a fixed order', () => {
    const groups = groupThreads(
      [
        thread('old', 'Old', localIso(2026, 10, 2)),
        thread('today', 'Today', localIso(2026, 11, 8, 9)),
        thread('pinned', 'Pinned', localIso(2026, 9, 1), localIso(2026, 11, 1)),
      ],
      NOW,
    )

    expect(groups.map((group) => group.id)).toEqual(['pinned', 'today', 'earlier'])
    expect(groups.map((group) => group.label)).toEqual(['Pinned', 'Today', 'Earlier'])
  })

  it('orders pinned threads by pin time and the rest by creation time, newest first', () => {
    const groups = groupThreads(
      [
        thread('a', 'A', localIso(2026, 11, 8, 1)),
        thread('b', 'B', localIso(2026, 11, 8, 9)),
        thread('p1', 'P1', localIso(2026, 11, 8, 2), localIso(2026, 11, 2)),
        thread('p2', 'P2', localIso(2026, 11, 8, 3), localIso(2026, 11, 5)),
      ],
      NOW,
    )

    expect(groups[0]?.threads.map((item) => item.id)).toEqual(['p2', 'p1'])
    expect(groups[1]?.threads.map((item) => item.id)).toEqual(['b', 'a'])
  })

  it('returns no groups for no threads', () => {
    expect(groupThreads([], NOW)).toEqual([])
  })
})

describe('filterThreads', () => {
  const threads = [thread('1', 'Quarterly  Sales review', localIso(2026, 11, 8)), thread('2', 'Hiring plan', localIso(2026, 11, 8))]

  it('matches case-insensitively and ignores extra whitespace', () => {
    expect(filterThreads(threads, '  sales   REVIEW ').map((item) => item.id)).toEqual(['1'])
  })

  it('returns every thread for a blank query', () => {
    expect(filterThreads(threads, '   ')).toHaveLength(2)
  })

  it('returns nothing when no title matches', () => {
    expect(filterThreads(threads, 'budget')).toEqual([])
  })
})

describe('flattenGroups', () => {
  it('puts each group heading before its chats so long lists can be windowed', () => {
    const groups = groupThreads(
      [thread('a', 'Pinned plan', localIso(2026, 10, 1), localIso(2026, 11, 8)), thread('b', 'Today chat', localIso(2026, 11, 8, 9))],
      NOW,
    )
    expect(flattenGroups(groups).map((row) => (row.kind === 'heading' ? `# ${row.label}` : row.thread.title))).toEqual([
      '# Pinned',
      'Pinned plan',
      '# Today',
      'Today chat',
    ])
    expect(flattenGroups([])).toEqual([])
  })
})
