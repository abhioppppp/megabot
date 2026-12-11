import { ArrowDown, ArrowUp, ArrowUpDown, Eye, RefreshCw, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'

import { IconButton } from '@/components/kit/Button'
import { Checkbox } from '@/components/ui/checkbox'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { isDeletable, type DocumentSort, type SortKey } from '@/features/documents/documentsTableModel'
import { formatBytes, formatUploadedAt } from '@/features/documents/format'
import { KindBadge } from '@/features/documents/KindBadge'
import { isInProgress } from '@/features/documents/queries'
import { StatusChip } from '@/features/documents/StatusChip'
import { fileExtension } from '@/features/documents/uploadValidation'
import { cn } from '@/lib/utils'

export interface DocumentsTableProps {
  documents: DocumentItem[]
  sort: DocumentSort
  selectedIds: ReadonlySet<string>
  pendingReindexId: string | null
  onSort: (key: SortKey) => void
  onToggle: (document: DocumentItem, selected: boolean) => void
  onToggleAll: (selected: boolean) => void
  onDelete: (document: DocumentItem) => void
  onReindex: (document: DocumentItem) => void
  onOpenDetails: (document: DocumentItem) => void
}

const CELL = 'px-3 py-2.5 align-middle'
const MEDIUM_ONLY = 'hidden @md:table-cell'
const WIDE_ONLY = 'hidden @2xl:table-cell'
const WIDEST_ONLY = 'hidden @3xl:table-cell'

interface SortHeaderProps {
  label: string
  sortKey: SortKey
  sort: DocumentSort
  onSort: (key: SortKey) => void
  className?: string
}

function SortIcon({ active, direction }: { active: boolean; direction: DocumentSort['direction'] }) {
  if (!active) {
    return <ArrowUpDown className="size-3 opacity-40 group-hover:opacity-80" aria-hidden="true" />
  }
  const Icon = direction === 'asc' ? ArrowUp : ArrowDown
  return <Icon className="size-3 text-foreground" aria-hidden="true" />
}

function SortHeader({ label, sortKey, sort, onSort, className }: SortHeaderProps) {
  const active = sort.key === sortKey
  const ariaSort = active ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none'
  return (
    <th scope="col" aria-sort={ariaSort} className={cn('px-1.5 py-1.5 font-medium', className)}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={cn(
          'group inline-flex items-center gap-1 rounded-md px-1.5 py-1 transition-colors motion-fast hover:bg-tint/5 hover:text-foreground focus-visible:outline-2',
          active && 'text-foreground',
        )}
      >
        {label}
        <SortIcon active={active} direction={sort.direction} />
      </button>
    </th>
  )
}

function FileTypeChip({ filename }: { filename: string }) {
  const extension = fileExtension(filename)
  return (
    <span className="rounded-sm border border-tint/10 bg-tint/5 px-1.5 py-px font-mono text-2xs text-foreground uppercase">
      {extension === '' ? '?' : extension}
    </span>
  )
}

function selectAllState(documents: readonly DocumentItem[], selectedIds: ReadonlySet<string>): boolean | 'indeterminate' {
  const selectable = documents.filter(isDeletable)
  const selected = selectable.filter((document) => selectedIds.has(document.id)).length
  if (selected === 0) {
    return false
  }
  return selected === selectable.length ? true : 'indeterminate'
}

function RowActions({ document, pendingReindexId, onDelete, onReindex, onOpenDetails }: Pick<DocumentsTableProps, 'pendingReindexId' | 'onDelete' | 'onReindex' | 'onOpenDetails'> & { document: DocumentItem }) {
  return (
    <div className="flex justify-end gap-0.5">
      <IconButton label={`Preview ${document.filename}`} icon={<Eye />} size="sm" onClick={() => onOpenDetails(document)} />
      <IconButton
        label={`Reindex ${document.filename}`}
        icon={<RefreshCw />}
        size="sm"
        disabled={isInProgress(document) || pendingReindexId === document.id}
        onClick={() => onReindex(document)}
      />
      <IconButton
        label={`Delete ${document.filename}`}
        icon={<Trash2 />}
        size="sm"
        disabled={!isDeletable(document)}
        onClick={() => onDelete(document)}
      />
    </div>
  )
}

function Row({ document, selected, children, onToggle, onOpenDetails }: { document: DocumentItem; selected: boolean; children: ReactNode } & Pick<DocumentsTableProps, 'onToggle' | 'onOpenDetails'>) {
  return (
    <tr
      data-state={selected ? 'selected' : undefined}
      className="border-b border-tint/6 transition-colors motion-fast last:border-0 hover:bg-tint/[0.03] data-[state=selected]:bg-accent"
    >
      <td className={cn(CELL, 'w-8 pr-0')}>
        <Checkbox
          checked={selected}
          disabled={!isDeletable(document)}
          onCheckedChange={(checked) => onToggle(document, checked === true)}
          aria-label={`Select ${document.filename}`}
        />
      </td>
      <td className={cn(CELL, 'w-full max-w-0 min-w-28 @lg:min-w-40')}>
        <button
          type="button"
          className="flex max-w-full items-baseline gap-1.5 text-left font-medium underline-offset-2 hover:underline focus-visible:outline-2"
          title={document.filename}
          onClick={() => onOpenDetails(document)}
        >
          <span className="truncate">{document.filename}</span>
          {document.version > 1 && <span className="shrink-0 text-2xs text-muted-foreground">v{document.version}</span>}
        </button>
        <span className="mt-1 block @md:hidden">
          <KindBadge document={document} />
        </span>
      </td>
      {children}
    </tr>
  )
}

export function DocumentsTable(props: DocumentsTableProps) {
  const { documents, sort, selectedIds, onSort, onToggleAll } = props
  const allState = selectAllState(documents, selectedIds)
  return (
    <div className="@container">
      <div className="glass overflow-x-auto rounded-2xl">
        <table className="w-full text-sm">
          <thead className="border-b border-tint/8 text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className={cn(CELL, 'w-8 pr-0')}>
                <Checkbox
                  checked={allState}
                  disabled={!documents.some(isDeletable)}
                  onCheckedChange={(checked) => onToggleAll(checked === true)}
                  aria-label="Select all shown documents"
                />
              </th>
              <SortHeader label="Name" sortKey="name" sort={sort} onSort={onSort} />
              <th scope="col" className={cn('px-3 py-1.5 font-medium', WIDE_ONLY)}>
                Type
              </th>
              <SortHeader label="Store" sortKey="kind" sort={sort} onSort={onSort} className={MEDIUM_ONLY} />
              <SortHeader label="Status" sortKey="status" sort={sort} onSort={onSort} />
              <SortHeader label="Size" sortKey="size" sort={sort} onSort={onSort} className={WIDE_ONLY} />
              <SortHeader label="Uploaded" sortKey="uploaded" sort={sort} onSort={onSort} className={WIDEST_ONLY} />
              <th scope="col" className="px-3 py-1.5">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {documents.map((document) => (
              <Row
                key={document.id}
                document={document}
                selected={selectedIds.has(document.id)}
                onToggle={props.onToggle}
                onOpenDetails={props.onOpenDetails}
              >
                <td className={cn(CELL, WIDE_ONLY)}>
                  <FileTypeChip filename={document.filename} />
                </td>
                <td className={cn(CELL, MEDIUM_ONLY)}>
                  <KindBadge document={document} />
                </td>
                <td className={CELL}>
                  <StatusChip document={document} />
                </td>
                <td className={cn(CELL, WIDE_ONLY, 'text-muted-foreground tabular-nums whitespace-nowrap')}>
                  {formatBytes(document.size_bytes)}
                </td>
                <td className={cn(CELL, WIDEST_ONLY, 'text-muted-foreground whitespace-nowrap')}>
                  {formatUploadedAt(document.created_at)}
                </td>
                <td className={cn(CELL, 'pl-0')}>
                  <RowActions
                    document={document}
                    pendingReindexId={props.pendingReindexId}
                    onDelete={props.onDelete}
                    onReindex={props.onReindex}
                    onOpenDetails={props.onOpenDetails}
                  />
                </td>
              </Row>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
