import { Search, Trash2, X } from 'lucide-react'
import type { KeyboardEvent } from 'react'

import { Button, IconButton } from '@/components/kit/Button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import type { DocumentFilters, StatusFilter, StoreFilter } from '@/features/documents/documentsTableModel'

const STORE_OPTIONS: readonly { value: StoreFilter; label: string }[] = [
  { value: 'all', label: 'All stores' },
  { value: 'prose', label: 'Prose' },
  { value: 'table', label: 'Table' },
  { value: 'hybrid', label: 'Hybrid' },
]

const STATUS_OPTIONS: readonly { value: StatusFilter; label: string }[] = [
  { value: 'all', label: 'Any status' },
  { value: 'ready', label: 'Ready' },
  { value: 'working', label: 'Processing' },
  { value: 'failed', label: 'Failed' },
]

interface DocumentsToolbarProps {
  query: string
  filters: DocumentFilters
  onQueryChange: (query: string) => void
  onFiltersChange: (filters: DocumentFilters) => void
}

export function DocumentsToolbar({ query, filters, onQueryChange, onFiltersChange }: DocumentsToolbarProps) {
  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape' && query !== '') {
      event.preventDefault()
      event.stopPropagation()
      onQueryChange('')
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="relative min-w-48 flex-1">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          type="search"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Search by file name"
          aria-label="Search documents"
          className="h-9 pr-8 pl-8 [&::-webkit-search-cancel-button]:hidden"
        />
        {query !== '' && (
          <IconButton
            label="Clear search"
            icon={<X />}
            size="xs"
            className="absolute top-1/2 right-1.5 -translate-y-1/2"
            onClick={() => onQueryChange('')}
          />
        )}
      </div>
      <Select value={filters.store} onValueChange={(store) => onFiltersChange({ ...filters, store: store as StoreFilter })}>
        <SelectTrigger aria-label="Filter by store" size="sm" className="w-36">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {STORE_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select value={filters.status} onValueChange={(status) => onFiltersChange({ ...filters, status: status as StatusFilter })}>
        <SelectTrigger aria-label="Filter by status" size="sm" className="w-36">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {STATUS_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

interface BulkBarProps {
  count: number
  onDelete: () => void
  onClear: () => void
}

export function BulkBar({ count, onDelete, onClear }: BulkBarProps) {
  return (
    <div
      role="region"
      aria-label="Selected documents"
      className="rise-in flex items-center gap-2 rounded-xl border border-violet-soft/30 bg-violet/10 px-3 py-1.5 text-sm"
    >
      <span className="font-medium" aria-live="polite">
        {count} selected
      </span>
      <span className="flex-1" />
      <Button variant="ghost" size="xs" onClick={onClear}>
        Clear selection
      </Button>
      <Button variant="danger" size="xs" onClick={onDelete}>
        <Trash2 aria-hidden="true" />
        Delete {count}
      </Button>
    </div>
  )
}
