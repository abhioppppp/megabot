import {
  Check,
  FileText,
  FolderOpen,
  Keyboard,
  MessageSquare,
  PanelRight,
  Pin,
  Plus,
  Search,
  Settings,
  Upload,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'

import { Shortcut } from '@/components/kit/Shortcut'
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command'
import { MODE_OPTIONS } from '@/features/chat/modeOptions'
import { useThreads } from '@/features/chat/queries'
import { useDocuments } from '@/features/documents/queries'
import { keysFor, MODE_SHORTCUTS, type ShortcutAction } from '@/features/shell/shortcutCatalog'
import type { ShellCommands } from '@/features/shell/useShellCommands'
import { cn } from '@/lib/utils'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'
import { useLayoutStore } from '@/stores/layoutStore'

interface PaletteItemProps {
  value: string
  icon: LucideIcon
  keywords?: string[]
  shortcut?: string[]
  iconClassName?: string
  trailing?: ReactNode
  disabled?: boolean
  onRun: () => void
  children: ReactNode
}

function PaletteItem({ value, icon: Icon, keywords, shortcut, iconClassName, trailing, disabled, onRun, children }: PaletteItemProps) {
  return (
    <CommandItem value={value} keywords={keywords} disabled={disabled} onSelect={onRun}>
      <Icon className={cn('size-4', iconClassName)} aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {trailing}
      {shortcut && shortcut.length > 0 ? <Shortcut keys={shortcut} className="ml-auto" /> : null}
    </CommandItem>
  )
}

interface GroupProps {
  run: (command: () => void) => void
  commands: ShellCommands
}

interface ActionEntry {
  value: string
  label: string
  icon: LucideIcon
  action?: ShortcutAction
  keywords?: string[]
  hidden?: boolean
  disabled?: boolean
  command: () => void
}

function actionEntries(commands: ShellCommands): ActionEntry[] {
  return [
    { value: 'new-chat', label: 'New chat', icon: Plus, action: 'newChat', keywords: ['start', 'conversation'], command: commands.newChat },
    {
      value: 'upload-documents',
      label: commands.isUploading ? 'Uploading…' : 'Upload documents',
      icon: Upload,
      keywords: ['file', 'add', 'import'],
      disabled: commands.isUploading,
      command: commands.uploadDocuments,
    },
    {
      value: 'toggle-trace',
      label: commands.layout.traceOpen ? 'Hide trace panel' : 'Show trace panel',
      icon: PanelRight,
      action: 'toggleTrace',
      keywords: ['reasoning', 'panel'],
      hidden: !commands.layout.showsTrace,
      command: commands.toggleTrace,
    },
    { value: 'search-chats', label: 'Search chats', icon: Search, action: 'searchChats', keywords: ['find', 'filter'], command: commands.searchChats },
    { value: 'open-documents', label: 'Manage documents', icon: FolderOpen, keywords: ['files', 'library'], command: commands.openDocuments },
    { value: 'open-settings', label: 'Open settings', icon: Settings, action: 'settings', keywords: ['preferences', 'quota'], command: commands.openSettings },
    { value: 'keyboard-shortcuts', label: 'Keyboard shortcuts', icon: Keyboard, action: 'shortcuts', keywords: ['help', 'keys'], command: commands.openShortcuts },
  ]
}

function ActionsGroup({ run, commands }: GroupProps) {
  return (
    <CommandGroup heading="Actions">
      {actionEntries(commands)
        .filter((entry) => !entry.hidden)
        .map((entry) => (
          <PaletteItem
            key={entry.value}
            value={entry.value}
            icon={entry.icon}
            keywords={[entry.label, ...(entry.keywords ?? [])]}
            shortcut={entry.action ? keysFor(entry.action) : undefined}
            disabled={entry.disabled}
            onRun={() => run(entry.command)}
          >
            {entry.label}
          </PaletteItem>
        ))}
    </CommandGroup>
  )
}

function ModesGroup({ run, commands }: GroupProps) {
  const currentMode = useChatOptionsStore((state) => state.mode)
  return (
    <CommandGroup heading="Answer mode">
      {MODE_OPTIONS.map((option, index) => {
        const current = option.value === currentMode
        return (
          <PaletteItem
            key={option.value}
            value={`mode-${option.value}`}
            icon={option.icon}
            iconClassName={option.tone}
            keywords={['mode', option.name, option.label, option.hint]}
            shortcut={MODE_SHORTCUTS[index]?.keys}
            trailing={current ? <Check className="size-4 text-violet-soft" aria-label="Current mode" /> : null}
            onRun={() => run(() => commands.setMode(option.value))}
          >
            {option.name}
            <span className="ml-2 text-xs text-muted-foreground">{option.hint}</span>
          </PaletteItem>
        )
      })}
    </CommandGroup>
  )
}

function ChatsGroup({ run, commands }: GroupProps) {
  const { data: threads } = useThreads()
  if (threads === undefined || threads.length === 0) {
    return null
  }
  return (
    <CommandGroup heading="Chats">
      {threads.map((thread) => (
        <PaletteItem
          key={thread.id}
          value={`thread-${thread.id}`}
          icon={thread.pinned_at === null ? MessageSquare : Pin}
          keywords={[thread.title, 'chat']}
          onRun={() => run(() => commands.openThread(thread.id))}
        >
          {thread.title}
        </PaletteItem>
      ))}
    </CommandGroup>
  )
}

function DocumentsGroup({ run, commands }: GroupProps) {
  const { data: documents } = useDocuments()
  if (documents === undefined || documents.length === 0) {
    return null
  }
  return (
    <CommandGroup heading="Documents">
      {documents.map((document) => (
        <PaletteItem
          key={document.id}
          value={`document-${document.id}`}
          icon={FileText}
          keywords={[document.filename, 'document', 'file']}
          trailing={document.status === 'ready' ? null : <span className="text-xs text-muted-foreground">{document.status}</span>}
          onRun={() => run(() => commands.openDocument(document.id))}
        >
          {document.filename}
        </PaletteItem>
      ))}
    </CommandGroup>
  )
}

function PaletteFooter() {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-glass-border px-3 py-2 text-2xs text-muted-foreground">
      <span className="inline-flex items-center gap-1.5">
        <Shortcut keys={['↑', '↓']} /> to move
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Shortcut keys={['Enter']} /> to run
      </span>
      <span className="inline-flex items-center gap-1.5">
        <Shortcut keys={['Esc']} /> to close
      </span>
    </div>
  )
}

export function CommandPalette({ commands }: { commands: ShellCommands }) {
  const open = useLayoutStore((state) => state.paletteOpen)
  const setOpen = useLayoutStore((state) => state.setPaletteOpen)

  function run(command: () => void) {
    setOpen(false)
    command()
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={setOpen}
      title="Command palette"
      description="Search for a command, chat or document"
      label="Search commands, chats and documents"
      showCloseButton={false}
      className="glass-strong top-[12dvh] translate-y-0 gap-0 sm:max-w-xl"
    >
      <CommandInput placeholder="Type a command or search…" />
      <CommandList className="max-h-[min(420px,60dvh)]">
        <CommandEmpty>No matching commands, chats or documents.</CommandEmpty>
        <ActionsGroup run={run} commands={commands} />
        <CommandSeparator />
        <ModesGroup run={run} commands={commands} />
        <ChatsGroup run={run} commands={commands} />
        <DocumentsGroup run={run} commands={commands} />
      </CommandList>
      <PaletteFooter />
    </CommandDialog>
  )
}
