import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { toast } from 'sonner'

import { ACCEPTED_EXTENSIONS, uploadDocument, type UploadResult } from '@/features/documents/documentsApi'
import { invalidateDocuments, rememberUploadedDocument } from '@/features/documents/queries'
import { splitUploads } from '@/features/documents/uploadValidation'
import { isUploadBusy, useUploadStore, type UploadEntry, type UploadPhase } from '@/stores/uploadStore'

export const ACCEPT_ATTRIBUTE = ACCEPTED_EXTENSIONS.map((extension) => `.${extension}`).join(',')

const OUTCOME_PHASE: Record<UploadResult['outcome'], UploadPhase> = {
  created: 'created',
  duplicate: 'duplicate',
  rejected: 'rejected',
}

let draining = false
let nextSequence = 0

function newEntry(file: File, phase: UploadPhase, message: string | null): UploadEntry {
  return {
    id: crypto.randomUUID(),
    sequence: (nextSequence += 1),
    file,
    filename: file.name,
    size: file.size,
    phase,
    progress: 0,
    message,
    documentId: null,
  }
}

export function resultMessage(result: UploadResult): string | null {
  if (result.outcome === 'duplicate') {
    const existing = result.document?.filename ?? result.filename
    const version = result.document === null ? '' : ` (v${result.document.version})`
    return `Already uploaded as ${existing}${version}.`
  }
  return result.outcome === 'rejected' ? (result.error ?? 'The server rejected this file.') : null
}

export function announceUploadResults(results: UploadResult[]) {
  const created = results.filter((result) => result.outcome === 'created')
  if (created.length > 0) {
    toast.success(created.length === 1 ? `Uploaded ${created[0]?.filename}` : `Uploaded ${created.length} files`, {
      description: 'Processing runs in the background.',
    })
  }
  for (const result of results) {
    if (result.outcome !== 'created') {
      const announce = result.outcome === 'duplicate' ? toast.info : toast.error
      const title = result.outcome === 'duplicate' ? `${result.filename} is a duplicate` : `${result.filename} was rejected`
      announce(title, { description: resultMessage(result) ?? undefined })
    }
  }
}

export function oldestWaiting(entries: readonly UploadEntry[]): UploadEntry | undefined {
  return entries
    .filter((entry) => entry.phase === 'waiting')
    .reduce<UploadEntry | undefined>((oldest, entry) => (oldest === undefined || entry.sequence < oldest.sequence ? entry : oldest), undefined)
}

function nextWaiting(): UploadEntry | undefined {
  return oldestWaiting(useUploadStore.getState().entries)
}

async function uploadEntry(queryClient: QueryClient, entry: UploadEntry): Promise<UploadResult | null> {
  const { update } = useUploadStore.getState()
  update(entry.id, { phase: 'uploading', progress: 0, message: null })
  try {
    const result = await uploadDocument(entry.file, (progress) => update(entry.id, { progress }))
    update(entry.id, {
      phase: OUTCOME_PHASE[result.outcome],
      progress: 1,
      message: resultMessage(result),
      documentId: result.document?.id ?? null,
    })
    if (result.outcome === 'created' && result.document !== null) {
      rememberUploadedDocument(queryClient, result.document)
    }
    return result
  } catch (error) {
    const message = error instanceof Error ? error.message : 'The upload failed.'
    update(entry.id, { phase: 'failed', message })
    toast.error(`Could not upload ${entry.filename}`, { description: message })
    return null
  }
}

async function drainQueue(queryClient: QueryClient): Promise<void> {
  if (draining) {
    return
  }
  draining = true
  const results: UploadResult[] = []
  try {
    for (let entry = nextWaiting(); entry !== undefined; entry = nextWaiting()) {
      const result = await uploadEntry(queryClient, entry)
      if (result !== null) {
        results.push(result)
      }
    }
  } finally {
    draining = false
  }
  announceUploadResults(results)
  await invalidateDocuments(queryClient)
}

function announceInvalid(count: number, firstReason: string | undefined) {
  if (count === 0) {
    return
  }
  const title = count === 1 ? 'One file was skipped' : `${count} files were skipped`
  toast.error(title, { description: firstReason })
}

export function useDocumentUploads() {
  const queryClient = useQueryClient()
  const isUploading = useUploadStore((state) => state.entries.some(isUploadBusy))

  const upload = useCallback(
    (files: readonly File[]) => {
      if (files.length === 0) {
        return
      }
      const { accepted, rejected } = splitUploads(files)
      const invalid = rejected.map(({ file, reason }) => newEntry(file, 'invalid', reason))
      const waiting = accepted.map((file) => newEntry(file, 'waiting', null))
      useUploadStore.getState().add([...waiting, ...invalid])
      announceInvalid(rejected.length, rejected[0]?.reason)
      void drainQueue(queryClient)
    },
    [queryClient],
  )

  const retry = useCallback(
    (entryId: string) => {
      useUploadStore.getState().update(entryId, { phase: 'waiting', progress: 0, message: null })
      void drainQueue(queryClient)
    },
    [queryClient],
  )

  return { upload, retry, isUploading }
}
