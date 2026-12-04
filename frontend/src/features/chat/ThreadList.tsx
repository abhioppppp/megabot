import { MessageSquare, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { NavLink, useMatch, useNavigate } from 'react-router'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import type { Thread } from '@/features/chat/chatApi'
import { useDeleteThread, useThreads } from '@/features/chat/queries'
import { cn } from '@/lib/utils'
import { useChatStreamStore } from '@/stores/chatStreamStore'

function useStreamingThreadId(): string | null {
  return useChatStreamStore((state) => (state.status === 'streaming' ? state.threadId : null))
}

interface ThreadItemProps {
  thread: Thread
  canDelete: boolean
  onDelete: (thread: Thread) => void
}

function ThreadItem({ thread, canDelete, onDelete }: ThreadItemProps) {
  return (
    <li className="group relative">
      <NavLink
        to={`/c/${thread.id}`}
        title={thread.title}
        className={({ isActive }) =>
          cn(
            'flex items-center gap-2 rounded-md px-3 py-2 pr-9 text-sm text-sidebar-foreground hover:bg-sidebar-accent',
            isActive && 'bg-sidebar-accent font-medium text-sidebar-accent-foreground',
          )
        }
      >
        <MessageSquare className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 truncate">{thread.title}</span>
      </NavLink>
      {canDelete && (
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          className="absolute top-1/2 right-1.5 -translate-y-1/2 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
          onClick={() => onDelete(thread)}
          aria-label={`Delete ${thread.title}`}
          title="Delete chat"
        >
          <Trash2 />
        </Button>
      )}
    </li>
  )
}

interface DeleteDialogProps {
  thread: Thread | null
  isDeleting: boolean
  errorMessage: string | null
  onCancel: () => void
  onConfirm: () => void
}

function DeleteThreadDialog({ thread, isDeleting, errorMessage, onCancel, onConfirm }: DeleteDialogProps) {
  return (
    <AlertDialog open={thread !== null} onOpenChange={(open) => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete this chat?</AlertDialogTitle>
          <AlertDialogDescription>
            “{thread?.title}” and all of its messages will be permanently deleted.
          </AlertDialogDescription>
        </AlertDialogHeader>
        {errorMessage !== null && <p className="text-sm text-destructive">{errorMessage}</p>}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={isDeleting}>Cancel</AlertDialogCancel>
          <AlertDialogAction variant="destructive" disabled={isDeleting} onClick={onConfirm}>
            {isDeleting ? 'Deleting…' : 'Delete'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function ThreadListBody({ onDelete }: { onDelete: (thread: Thread) => void }) {
  const { data: threads, isPending, isError } = useThreads()
  const streamingThreadId = useStreamingThreadId()

  if (isPending) {
    return <p className="px-3 py-2 text-sm text-muted-foreground">Loading chats…</p>
  }
  if (isError) {
    return <p className="px-3 py-2 text-sm text-destructive">Could not load chats.</p>
  }
  if (threads.length === 0) {
    return <p className="px-3 py-2 text-sm text-muted-foreground">No chats yet.</p>
  }
  return (
    <ul className="grid gap-0.5">
      {threads.map((thread) => (
        <ThreadItem
          key={thread.id}
          thread={thread}
          canDelete={thread.id !== streamingThreadId}
          onDelete={onDelete}
        />
      ))}
    </ul>
  )
}

export function ThreadList() {
  const navigate = useNavigate()
  const activeThreadId = useMatch('/c/:threadId')?.params.threadId
  const deleteMutation = useDeleteThread()
  const [pendingDelete, setPendingDelete] = useState<Thread | null>(null)

  function openDeleteDialog(thread: Thread) {
    deleteMutation.reset()
    setPendingDelete(thread)
  }

  function confirmDelete() {
    if (pendingDelete === null) {
      return
    }
    const deletedId = pendingDelete.id
    deleteMutation.mutate(deletedId, {
      onSuccess: () => {
        setPendingDelete(null)
        if (deletedId === activeThreadId) {
          navigate('/')
        }
      },
    })
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <Button variant="outline" className="justify-start" onClick={() => navigate('/')}>
        <Plus />
        New chat
      </Button>
      <nav className="-mx-1 min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-1" aria-label="Chats">
        <ThreadListBody onDelete={openDeleteDialog} />
      </nav>
      <DeleteThreadDialog
        thread={pendingDelete}
        isDeleting={deleteMutation.isPending}
        errorMessage={deleteMutation.error?.message ?? null}
        onCancel={() => setPendingDelete(null)}
        onConfirm={confirmDelete}
      />
    </div>
  )
}
