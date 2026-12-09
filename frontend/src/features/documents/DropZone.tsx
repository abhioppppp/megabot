import { FileUp, Loader2 } from 'lucide-react'
import { useId } from 'react'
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
  const limitsId = useId()

  return (
    <div
      {...getRootProps({
        role: 'button',
        'aria-label': 'Upload documents: drop files here or press Enter to choose',
        'aria-describedby': limitsId,
      })}
      className={cn(
        'group flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-white/12 bg-white/[0.02] text-center transition-colors motion-base outline-none hover:border-violet-soft/50 hover:bg-violet/[0.05] focus-visible:border-violet-soft focus-visible:ring-3 focus-visible:ring-ring/50',
        compact ? 'px-4 py-5' : 'px-6 py-9',
        isDragActive && 'border-violet-soft bg-violet/10 shadow-halo',
      )}
    >
      <input {...getInputProps({ accept: ACCEPT_ATTRIBUTE })} />
      <span
        className={cn(
          'grid place-items-center rounded-xl border border-glass-border bg-glass text-violet-soft transition-transform motion-base group-hover:-translate-y-0.5',
          compact ? 'size-9' : 'size-11',
        )}
      >
        <Icon className={cn('size-5', isUploading && 'animate-spin')} aria-hidden="true" />
      </span>
      <p className="text-sm font-medium text-foreground">
        {isDragActive ? 'Drop to upload' : 'Drop files here or click to choose'}
      </p>
      <p id={limitsId} className="max-w-md text-xs text-muted-foreground">
        {ACCEPTED_LABEL} · up to {formatBytes(MAX_UPLOAD_BYTES)} each · {MAX_FILES_PER_DROP} files at a time
      </p>
    </div>
  )
}
