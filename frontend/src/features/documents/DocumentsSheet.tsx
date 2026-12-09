import { ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/components/kit/Button'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { DocumentsManager } from '@/features/documents/DocumentsManager'
import { useLayoutStore } from '@/stores/layoutStore'

export function DocumentsSheet() {
  const open = useLayoutStore((state) => state.documentsSheetOpen)
  const setOpen = useLayoutStore((state) => state.setDocumentsSheetOpen)
  const [detailsId, setDetailsId] = useState<string | null>(null)

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto sm:max-w-2xl">
        <SheetHeader className="flex-row items-start justify-between gap-3 pr-12">
          <div className="grid gap-1">
            <SheetTitle className="font-heading text-lg">Documents</SheetTitle>
            <SheetDescription>Upload files, watch them process and preview what was stored.</SheetDescription>
          </div>
          <Button asChild variant="ghost" size="xs">
            <Link to="/documents" onClick={() => setOpen(false)}>
              <ExternalLink aria-hidden="true" />
              Full page
            </Link>
          </Button>
        </SheetHeader>
        <div className="px-4 pb-6">
          <DocumentsManager detailsId={detailsId} onDetailsChange={setDetailsId} compact />
        </div>
      </SheetContent>
    </Sheet>
  )
}
