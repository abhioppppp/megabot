import { Loader2, Upload } from 'lucide-react'
import { useRef, useState, type ChangeEvent, type DragEvent, type KeyboardEvent } from 'react'

import { ACCEPTED_EXTENSIONS } from '@/features/documents/documentsApi'
import { cn } from '@/lib/utils'

const ACCEPT_ATTRIBUTE = ACCEPTED_EXTENSIONS.map((extension) => `.${extension}`).join(',')

interface DropZoneProps {
  isUploading: boolean
  onFiles: (files: File[]) => void
}

function hasFiles(event: DragEvent<HTMLDivElement>): boolean {
  return Array.from(event.dataTransfer.types).includes('Files')
}

export function DropZone({ isUploading, onFiles }: DropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [isDragging, setIsDragging] = useState(false)

  function submit(fileList: FileList | null) {
    const files = Array.from(fileList ?? [])
    if (files.length > 0 && !isUploading) {
      onFiles(files)
    }
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    if (!hasFiles(event)) {
      return
    }
    event.preventDefault()
    setIsDragging(true)
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(false)
    submit(event.dataTransfer.files)
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    submit(event.target.files)
    event.target.value = ''
  }

  function openPicker() {
    if (!isUploading) {
      inputRef.current?.click()
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      openPicker()
    }
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label="Upload documents"
      aria-disabled={isUploading}
      onClick={openPicker}
      onKeyDown={handleKeyDown}
      onDragOver={handleDragOver}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
      className={cn(
        'flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-border px-6 py-10 text-center transition-colors outline-none hover:bg-muted/40 focus-visible:ring-3 focus-visible:ring-ring/50',
        isDragging && 'border-primary bg-primary/5',
        isUploading && 'cursor-progress opacity-70',
      )}
    >
      {isUploading ? (
        <Loader2 className="size-6 animate-spin text-muted-foreground" />
      ) : (
        <Upload className="size-6 text-muted-foreground" />
      )}
      <p className="text-sm font-medium">
        {isUploading ? 'Uploading…' : 'Drop files here or click to choose'}
      </p>
      <p className="text-xs text-muted-foreground">
        {ACCEPTED_EXTENSIONS.map((extension) => extension.toUpperCase()).join(', ')}
      </p>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={ACCEPT_ATTRIBUTE}
        className="hidden"
        onChange={handleInputChange}
      />
    </div>
  )
}
