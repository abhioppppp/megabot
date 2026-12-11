import { FileUp, Loader2 } from 'lucide-react'
import { useDropzone } from 'react-dropzone'

import { ACCEPTED_EXTENSIONS } from '@/features/documents/documentsApi'
import { formatBytes } from '@/features/documents/format'
import { ACCEPT_ATTRIBUTE } from '@/features/documents/useDocumentUploads'
import { MAX_FILES_PER_DROP, MAX_UPLOAD_BYTES } from '@/features/documents/uploadValidation'
import { cn } from '@/lib/utils'

interface DropZoneProps {
  isUploading: boolean
  onFiles: (files: File[]) => void
  compact?: boolean
}

const ACCEPTED_LABEL = ACCEPTED_EXTENSIONS.map((extension) => extension.toUpperCase()).join(', ')

export function DropZone({ isUploading, onFiles, compact = false }: DropZoneProps) {
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop: (files) => onFiles(files),
    multiple: true,
  })
  const Icon = isUploading ? Loader2 : FileUp

  return (
    <>
      <input {...getInputProps({ accept: ACCEPT_ATTRIBUTE })} />
      <div
        {...getRootProps({
          role: 'button',
        })}
        className={cn(
          'group flex cursor-pointer items-center gap-3 rounded-lg border border-dashed border-input bg-surface text-left transition-colors motion-fast outline-none hover:border-muted-foreground hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring',
          compact ? 'px-3 py-3' : 'px-4 py-4',
          isDragActive && 'border-solid border-primary bg-accent',
        )}
      >
        <span className="grid size-9 shrink-0 place-items-center rounded-md border border-border bg-background text-muted-foreground">
          <Icon className={cn('size-4', isUploading && 'animate-spin')} aria-hidden="true" />
        </span>
        <span className="grid min-w-0 gap-0.5">
          <span className="text-sm font-medium text-foreground">
            {isDragActive ? 'Drop to upload' : 'Drop files here or click to choose'}
          </span>
          <span className="text-xs text-muted-foreground">
            {ACCEPTED_LABEL}. Up to {formatBytes(MAX_UPLOAD_BYTES)} each, {MAX_FILES_PER_DROP} files at a time.
          </span>
        </span>
      </div>
    </>
  )
}
