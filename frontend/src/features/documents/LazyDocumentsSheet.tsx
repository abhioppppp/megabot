import { lazy, Suspense } from 'react'

import { useOpenedOnce } from '@/hooks/useOpenedOnce'
import { useLayoutStore } from '@/stores/layoutStore'

const DocumentsSheet = lazy(() =>
  import('@/features/documents/DocumentsSheet').then((module) => ({ default: module.DocumentsSheet })),
)

export function LazyDocumentsSheet() {
  const opened = useOpenedOnce(useLayoutStore((state) => state.documentsSheetOpen))
  if (!opened) {
    return null
  }
  return (
    <Suspense fallback={null}>
      <DocumentsSheet />
    </Suspense>
  )
}
