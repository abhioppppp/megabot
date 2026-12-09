import type { Thread } from '@/features/chat/chatApi'

export type ThreadGroupId = 'pinned' | 'today' | 'yesterday' | 'earlier'

export interface ThreadGroup {
  id: ThreadGroupId
  label: string
  threads: Thread[]
}

const GROUP_LABELS: Record<ThreadGroupId, string> = {
  pinned: 'Pinned',
  today: 'Today',
  yesterday: 'Yesterday',
  earlier: 'Earlier',
}

const GROUP_ORDER: readonly ThreadGroupId[] = ['pinned', 'today', 'yesterday', 'earlier']

function normalizeText(text: string): string {
  return text.toLocaleLowerCase().split(/\s+/).filter(Boolean).join(' ')
}

export function filterThreads(threads: readonly Thread[], query: string): Thread[] {
  const needle = normalizeText(query)
  if (needle === '') {
    return [...threads]
  }
  return threads.filter((thread) => normalizeText(thread.title).includes(needle))
}

function startOfLocalDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
}

function timestamp(value: string): number {
  const parsed = Date.parse(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

export function dateGroupFor(createdAt: string, now: Date): Exclude<ThreadGroupId, 'pinned'> {
  const today = startOfLocalDay(now)
  const yesterday = startOfLocalDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))
  const created = timestamp(createdAt)
  if (created >= today) {
    return 'today'
  }
  if (created >= yesterday) {
    return 'yesterday'
  }
  return 'earlier'
}

function groupIdFor(thread: Thread, now: Date): ThreadGroupId {
  return thread.pinned_at === null ? dateGroupFor(thread.created_at, now) : 'pinned'
}

function byPinnedNewest(left: Thread, right: Thread): number {
  return timestamp(right.pinned_at ?? '') - timestamp(left.pinned_at ?? '')
}

function byCreatedNewest(left: Thread, right: Thread): number {
  return timestamp(right.created_at) - timestamp(left.created_at)
}

export function groupThreads(threads: readonly Thread[], now: Date = new Date()): ThreadGroup[] {
  const buckets = new Map<ThreadGroupId, Thread[]>(GROUP_ORDER.map((id) => [id, []]))
  for (const thread of threads) {
    buckets.get(groupIdFor(thread, now))?.push(thread)
  }
  return GROUP_ORDER.flatMap((id) => {
    const members = buckets.get(id) ?? []
    if (members.length === 0) {
      return []
    }
    const sorted = [...members].sort(id === 'pinned' ? byPinnedNewest : byCreatedNewest)
    return [{ id, label: GROUP_LABELS[id], threads: sorted }]
  })
}

export type ThreadRow =
  | { kind: 'heading'; key: string; groupId: ThreadGroupId; label: string }
  | { kind: 'thread'; key: string; thread: Thread }

export function flattenGroups(groups: readonly ThreadGroup[]): ThreadRow[] {
  return groups.flatMap((group): ThreadRow[] => [
    { kind: 'heading', key: `heading-${group.id}`, groupId: group.id, label: group.label },
    ...group.threads.map((thread): ThreadRow => ({ kind: 'thread', key: thread.id, thread })),
  ])
}
