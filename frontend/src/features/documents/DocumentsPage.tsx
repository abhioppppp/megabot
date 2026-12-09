import { useSearchParams } from 'react-router'

import { DocumentsManager } from '@/features/documents/DocumentsManager'

const DOCUMENT_PARAM = 'doc'

function useOpenDocumentParam() {
  const [searchParams, setSearchParams] = useSearchParams()
  const detailsId = searchParams.get(DOCUMENT_PARAM)

  function setDetailsId(documentId: string | null) {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (documentId === null) {
          next.delete(DOCUMENT_PARAM)
        } else {
          next.set(DOCUMENT_PARAM, documentId)
        }
        return next
      },
      { replace: documentId === null },
    )
  }

  return [detailsId, setDetailsId] as const
}

export function DocumentsPage() {
  const [detailsId, setDetailsId] = useOpenDocumentParam()
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid w-full max-w-5xl gap-6 px-6 py-8">
        <header className="grid gap-1">
          <h1 className="font-heading text-2xl font-semibold">Documents</h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Each file is checked, parsed, profiled and routed in the background: tables go to SQL, text goes to the
            search index, and hybrid files go to both. Open a file to preview what was stored.
          </p>
        </header>
        <DocumentsManager detailsId={detailsId} onDetailsChange={setDetailsId} />
      </div>
    </div>
  )
}
