import { ACCEPTED_EXTENSIONS } from '@/features/documents/documentsApi'
import { formatBytes } from '@/features/documents/format'

export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024
export const MAX_FILES_PER_DROP = 20

export interface UploadCandidate {
  name: string
  size: number
}

export interface RejectedUpload<FileLike extends UploadCandidate> {
  file: FileLike
  reason: string
}

export interface UploadSplit<FileLike extends UploadCandidate> {
  accepted: FileLike[]
  rejected: RejectedUpload<FileLike>[]
}

const ACCEPTED: ReadonlySet<string> = new Set(ACCEPTED_EXTENSIONS)

export function fileExtension(filename: string): string {
  const dot = filename.lastIndexOf('.')
  return dot > 0 ? filename.slice(dot + 1).toLowerCase() : ''
}

export function uploadProblem(file: UploadCandidate): string | null {
  const extension = fileExtension(file.name)
  if (!ACCEPTED.has(extension)) {
    const shown = extension === '' ? 'Files without an extension' : `.${extension} files`
    return `${shown} are not supported.`
  }
  if (file.size === 0) {
    return 'The file is empty.'
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `The file (${formatBytes(file.size)}) is larger than the ${formatBytes(MAX_UPLOAD_BYTES)} limit.`
  }
  return null
}

export function splitUploads<FileLike extends UploadCandidate>(files: readonly FileLike[]): UploadSplit<FileLike> {
  const accepted: FileLike[] = []
  const rejected: RejectedUpload<FileLike>[] = []
  for (const file of files) {
    const problem = uploadProblem(file)
    if (problem !== null) {
      rejected.push({ file, reason: problem })
    } else if (accepted.length >= MAX_FILES_PER_DROP) {
      rejected.push({ file, reason: `Upload at most ${MAX_FILES_PER_DROP} files at a time.` })
    } else {
      accepted.push(file)
    }
  }
  return { accepted, rejected }
}
