import { Check, ChevronDown, FileSearch } from 'lucide-react'
import { useShallow } from 'zustand/react/shallow'

import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useSearchableDocuments } from '@/features/chat/retrievalOptions'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { cn } from '@/lib/utils'
import { useChatOptionsStore } from '@/stores/chatOptionsStore'

function scopeLabel(selected: DocumentItem[]): string {
  const [first] = selected
  if (first === undefined) {
    return 'All documents'
  }
  return selected.length === 1 ? first.filename : `${selected.length} documents`
}

function ScopeOption({ document, checked }: { document: DocumentItem; checked: boolean }) {
  const toggle = useChatOptionsStore((state) => state.toggleScopedDocument)
  return (
    <button
      type="button"
      role="menuitemcheckbox"
      aria-checked={checked}
      onClick={() => toggle(document.id)}
      className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
    >
      <span
        className={cn(
          'flex size-4 shrink-0 items-center justify-center rounded border border-input',
          checked && 'border-primary bg-primary text-primary-foreground',
        )}
      >
        {checked && <Check className="size-3" />}
      </span>
      <span className="truncate" title={document.filename}>
        {document.filename}
      </span>
    </button>
  )
}

function ScopeSelector({ disabled }: { disabled: boolean }) {
  const available = useSearchableDocuments()
  const { scopedDocumentIds, clearScope } = useChatOptionsStore(
    useShallow((state) => ({ scopedDocumentIds: state.scopedDocumentIds, clearScope: state.clearScope })),
  )
  const selected = available.filter((document) => scopedDocumentIds.includes(document.id))
  return (
    <Popover>
      <PopoverTrigger
        disabled={disabled}
        className="inline-flex max-w-56 items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
      >
        <span className="truncate">{scopeLabel(selected)}</span>
        <ChevronDown className="size-3 shrink-0" />
      </PopoverTrigger>
      <PopoverContent align="start" side="top" className="w-80 gap-1 p-1.5">
        <button
          type="button"
          role="menuitemradio"
          aria-checked={selected.length === 0}
          onClick={clearScope}
          className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-sm font-medium hover:bg-muted"
        >
          All documents
          {selected.length === 0 && <Check className="size-4 text-primary" />}
        </button>
        <div className="my-1 h-px bg-border" />
        {available.length === 0 ? (
          <p className="px-2 py-1.5 text-sm text-muted-foreground">
            No searchable documents yet. Upload text documents on the Documents page.
          </p>
        ) : (
          <div className="max-h-64 overflow-y-auto">
            {available.map((document) => (
              <ScopeOption key={document.id} document={document} checked={scopedDocumentIds.includes(document.id)} />
            ))}
          </div>
        )}
      </PopoverContent>
    </Popover>
  )
}

export function DocumentControls({ disabled }: { disabled: boolean }) {
  const { useDocuments, setUseDocuments } = useChatOptionsStore(
    useShallow((state) => ({ useDocuments: state.useDocuments, setUseDocuments: state.setUseDocuments })),
  )
  return (
    <div className="flex items-center gap-1">
      <button
        type="button"
        aria-pressed={useDocuments}
        disabled={disabled}
        onClick={() => setUseDocuments(!useDocuments)}
        className={cn(
          'inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs font-medium disabled:opacity-50',
          useDocuments
            ? 'border-primary/40 bg-primary/10 text-primary'
            : 'border-border text-muted-foreground hover:bg-muted hover:text-foreground',
        )}
      >
        <FileSearch className="size-3.5" />
        Use documents
      </button>
      {useDocuments && <ScopeSelector disabled={disabled} />}
    </div>
  )
}
