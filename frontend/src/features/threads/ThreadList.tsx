import { useDebouncedValue } from '@mantine/hooks'
import { MessageSquare, SearchX } from 'lucide-react'
import { lazy, Suspense, useMemo, useRef, useState, type RefObject } from 'react'
import { useMatch, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { Button } from '@/components/kit/Button'
import { LoadingRegion, SkeletonList } from '@/components/kit/Skeleton'
import { EmptyState, ErrorState } from '@/components/kit/States'
import type { Thread } from '@/features/chat/chatApi'
import { useDeleteThread, useThreads, useUpdateThread } from '@/features/chat/queries'
import { DeleteThreadDialog } from '@/features/threads/DeleteThreadDialog'
import { filterThreads, groupThreads, type ThreadGroup } from '@/features/threads/threadGroups'
import { ThreadItem } from '@/features/threads/ThreadItem'
import { GROUP_HEADING_CLASS, useStreamingThreadId, type ThreadActions } from '@/features/threads/threadListShared'
import { ThreadSearch } from '@/features/threads/ThreadSearch'
import { shouldVirtualize } from '@/lib/virtualization'

const SEARCH_DEBOUNCE_MS = 200

const VirtualThreadRows = lazy(() => import('@/features/threads/VirtualThreadRows'))

function ThreadGroupSection({ group, actions }: { group: ThreadGroup; actions: ThreadActions }) {
  const streamingThreadId = useStreamingThreadId()
  const headingId = `thread-group-${group.id}`
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-0.5">
      <h3 id={headingId} className={GROUP_HEADING_CLASS}>
        {group.label}
      </h3>
      <ul className="flex flex-col gap-0.5">
        {group.threads.map((thread) => (
          <ThreadItem key={thread.id} thread={thread} isBusy={thread.id === streamingThreadId} {...actions} />
        ))}
      </ul>
    </section>
  )
}

function SearchSummary({ query, count }: { query: string; count: number }) {
  if (query.trim() === '') {
    return null
  }
  return (
    <p className="sr-only" role="status">
      {count === 1 ? '1 chat matches' : `${count} chats match`}
    </p>
  )
}

interface ThreadListBodyProps {
  query: string
  actions: ThreadActions
  onClearSearch: () => void
  scrollRef: RefObject<HTMLElement | null>
}

function ThreadListBody({ query, actions, onClearSearch, scrollRef }: ThreadListBodyProps) {
  const { data: threads, isPending, isError, refetch, isRefetching } = useThreads()
  const groups = useMemo(() => groupThreads(filterThreads(threads ?? [], query)), [threads, query])

  if (isPending) {
    return (
      <LoadingRegion label="Loading chats">
        <SkeletonList rows={6} />
      </LoadingRegion>
    )
  }
  if (isError) {
    return (
      <ErrorState
        compact
        title="Could not load chats"
        message="Check that the API is running, then try again."
        onRetry={() => void refetch()}
        retrying={isRefetching}
      />
    )
  }
  if (threads.length === 0) {
    return (
      <EmptyState compact icon={MessageSquare} title="No chats yet" description="Start a new chat and it will appear here." />
    )
  }
  const matchCount = groups.reduce((total, group) => total + group.threads.length, 0)
  if (matchCount === 0) {
    return (
      <>
        <SearchSummary query={query} count={0} />
        <EmptyState
          compact
          icon={SearchX}
          title="No matching chats"
          description={`Nothing matches “${query.trim()}”.`}
          action={
            <Button variant="ghost" size="sm" onClick={onClearSearch}>
              Clear search
            </Button>
          }
        />
      </>
    )
  }
  return (
    <>
      <SearchSummary query={query} count={matchCount} />
      {shouldVirtualize(matchCount) ? (
        <Suspense fallback={<SkeletonList rows={6} />}>
          <VirtualThreadRows groups={groups} actions={actions} scrollRef={scrollRef} />
        </Suspense>
      ) : (
        groups.map((group) => <ThreadGroupSection key={group.id} group={group} actions={actions} />)
      )}
    </>
  )
}

function useThreadActions(onNavigate?: () => void) {
  const navigate = useNavigate()
  const activeThreadId = useMatch('/c/:threadId')?.params.threadId
  const updateMutation = useUpdateThread()
  const deleteMutation = useDeleteThread()
  const [pendingDelete, setPendingDelete] = useState<Thread | null>(null)

  function rename(thread: Thread, title: string) {
    updateMutation.mutate(
      { threadId: thread.id, update: { title } },
      { onError: (error) => toast.error('Could not rename the chat', { description: error.message }) },
    )
  }

  function togglePin(thread: Thread) {
    const pinned = thread.pinned_at === null
    updateMutation.mutate(
      { threadId: thread.id, update: { pinned } },
      {
        onError: (error) =>
          toast.error(pinned ? 'Could not pin the chat' : 'Could not unpin the chat', { description: error.message }),
      },
    )
  }

  function requestDelete(thread: Thread) {
    deleteMutation.reset()
    setPendingDelete(thread)
  }

  function confirmDelete() {
    if (pendingDelete === null) {
      return
    }
    const deleted = pendingDelete
    deleteMutation.mutate(deleted.id, {
      onSuccess: () => {
        setPendingDelete(null)
        toast.success('Chat deleted', { description: deleted.title })
        if (deleted.id === activeThreadId) {
          navigate('/')
        }
      },
    })
  }

  const actions: ThreadActions = { onNavigate, onRename: rename, onTogglePin: togglePin, onDelete: requestDelete }
  const dialog = (
    <DeleteThreadDialog
      thread={pendingDelete}
      isDeleting={deleteMutation.isPending}
      errorMessage={deleteMutation.error?.message ?? null}
      onCancel={() => setPendingDelete(null)}
      onConfirm={confirmDelete}
    />
  )
  return { actions, dialog }
}

export function ThreadList({ onNavigate }: { onNavigate?: () => void }) {
  const [query, setQuery] = useState('')
  const [debouncedQuery] = useDebouncedValue(query, SEARCH_DEBOUNCE_MS)
  const { actions, dialog } = useThreadActions(onNavigate)
  const effectiveQuery = query === '' ? '' : debouncedQuery
  const scrollRef = useRef<HTMLElement>(null)

  return (
    <section aria-labelledby="sidebar-chats" className="flex min-h-0 flex-1 flex-col gap-2">
      <h2 id="sidebar-chats" className="sr-only">
        Chats
      </h2>
      <ThreadSearch value={query} onChange={setQuery} />
      <nav ref={scrollRef} className="-mx-1 min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-1" aria-label="Chats">
        <ThreadListBody query={effectiveQuery} actions={actions} onClearSearch={() => setQuery('')} scrollRef={scrollRef} />
      </nav>
      {dialog}
    </section>
  )
}
