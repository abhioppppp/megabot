import { MessageSquare, MoreHorizontal, Pencil, Pin, PinOff, Trash2 } from 'lucide-react'
import { useRef, useState, type ComponentProps, type KeyboardEvent } from 'react'
import { NavLink } from 'react-router'

import { IconButton } from '@/components/kit/Button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { Thread } from '@/features/chat/chatApi'
import { cleanTitle, MAX_THREAD_TITLE_LENGTH } from '@/features/threads/threadTitle'
import { cn } from '@/lib/utils'

interface ThreadItemProps {
  thread: Thread
  isBusy: boolean
  onNavigate?: () => void
  onRename: (thread: Thread, title: string) => void
  onTogglePin: (thread: Thread) => void
  onDelete: (thread: Thread) => void
  rowProps?: ThreadRowProps
}

export type ThreadRowProps = Pick<ComponentProps<'li'>, 'ref' | 'style' | 'className'> & { 'data-index'?: number }

interface RenameFieldProps {
  initialTitle: string
  onSubmit: (title: string) => void
  onCancel: () => void
}

function RenameField({ initialTitle, onSubmit, onCancel }: RenameFieldProps) {
  const [draft, setDraft] = useState(initialTitle)
  const settled = useRef(false)

  function finish(save: boolean) {
    if (settled.current) {
      return
    }
    settled.current = true
    const title = cleanTitle(draft)
    if (save && title !== '' && title !== initialTitle) {
      onSubmit(title)
    } else {
      onCancel()
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault()
      finish(true)
    } else if (event.key === 'Escape') {
      event.preventDefault()
      event.stopPropagation()
      finish(false)
    }
  }

  return (
    <input
      value={draft}
      onChange={(event) => setDraft(event.target.value)}
      onKeyDown={handleKeyDown}
      onBlur={() => finish(true)}
      onFocus={(event) => event.target.select()}
      maxLength={MAX_THREAD_TITLE_LENGTH}
      aria-label="Chat title"
      autoFocus
      className="h-9 w-full rounded-lg border border-violet-soft/60 bg-white/[0.04] px-2.5 text-sm text-foreground ring-3 ring-violet-soft/20 outline-none"
    />
  )
}

interface ThreadMenuProps {
  thread: Thread
  isBusy: boolean
  onRename: () => void
  onTogglePin: () => void
  onDelete: () => void
}

function ThreadMenu({ thread, isBusy, onRename, onTogglePin, onDelete }: ThreadMenuProps) {
  const renameChosen = useRef(false)
  const pinned = thread.pinned_at !== null
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <IconButton
          label={`Actions for ${thread.title}`}
          icon={<MoreHorizontal />}
          size="xs"
          showTooltip={false}
          className="absolute top-1/2 right-1.5 -translate-y-1/2 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 data-[state=open]:opacity-100 pointer-coarse:opacity-100"
        />
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        side="right"
        className="w-44"
        onCloseAutoFocus={(event) => {
          if (renameChosen.current) {
            event.preventDefault()
            renameChosen.current = false
            onRename()
          }
        }}
      >
        <DropdownMenuItem onSelect={() => (renameChosen.current = true)}>
          <Pencil aria-hidden="true" />
          Rename
          <DropdownMenuShortcut>F2</DropdownMenuShortcut>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={onTogglePin}>
          {pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
          {pinned ? 'Unpin' : 'Pin'}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" disabled={isBusy} onSelect={onDelete}>
          <Trash2 aria-hidden="true" />
          Delete
          <DropdownMenuShortcut>Del</DropdownMenuShortcut>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function ThreadItem({ thread, isBusy, onNavigate, onRename, onTogglePin, onDelete, rowProps }: ThreadItemProps) {
  const [editing, setEditing] = useState(false)
  const linkRef = useRef<HTMLAnchorElement>(null)
  const Icon = thread.pinned_at === null ? MessageSquare : Pin

  function stopEditing() {
    setEditing(false)
    requestAnimationFrame(() => linkRef.current?.focus())
  }

  function handleLinkKeyDown(event: KeyboardEvent<HTMLAnchorElement>) {
    if (event.key === 'F2') {
      event.preventDefault()
      setEditing(true)
    } else if (event.key === 'Delete' && !isBusy) {
      event.preventDefault()
      onDelete(thread)
    }
  }

  if (editing) {
    return (
      <li {...rowProps}>
        <RenameField
          initialTitle={thread.title}
          onCancel={stopEditing}
          onSubmit={(title) => {
            onRename(thread, title)
            stopEditing()
          }}
        />
      </li>
    )
  }

  return (
    <li {...rowProps} className={cn('group relative', rowProps?.className)}>
      <NavLink
        ref={linkRef}
        to={`/c/${thread.id}`}
        title={thread.title}
        onClick={onNavigate}
        onKeyDown={handleLinkKeyDown}
        onDoubleClick={() => setEditing(true)}
        aria-keyshortcuts="F2 Delete"
        className={({ isActive }) =>
          cn(
            'flex items-center gap-2 rounded-lg border border-transparent px-2.5 py-2 text-sm group-focus-within:pr-9 group-hover:pr-9 group-has-[[data-state=open]]:pr-9 pointer-coarse:pr-9 text-sidebar-foreground transition-colors motion-fast hover:bg-sidebar-accent',
            isActive && 'border-glass-border bg-sidebar-accent font-medium text-sidebar-accent-foreground',
          )
        }
      >
        <Icon
          className={cn('size-4 shrink-0', thread.pinned_at === null ? 'text-muted-foreground' : 'text-violet-soft')}
          aria-hidden="true"
        />
        <span className="min-w-0 truncate">{thread.title}</span>
        {isBusy ? <span className="sr-only">(answering)</span> : null}
      </NavLink>
      <ThreadMenu
        thread={thread}
        isBusy={isBusy}
        onRename={() => setEditing(true)}
        onTogglePin={() => onTogglePin(thread)}
        onDelete={() => onDelete(thread)}
      />
    </li>
  )
}
