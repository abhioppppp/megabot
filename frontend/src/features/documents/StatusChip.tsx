import { StatusBadge } from '@/components/kit/Badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import type { DocumentItem } from '@/features/documents/documentsApi'
import { pipelineStages, pipelineSummary } from '@/features/documents/pipeline'

type StatusDocument = Pick<DocumentItem, 'status' | 'step' | 'error'>

function FailedChip({ document }: { document: StatusDocument }) {
  const summary = pipelineSummary(pipelineStages(document))
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusBadge tone="error" tabIndex={0} className="cursor-help focus-visible:outline-2">
          Failed
        </StatusBadge>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm whitespace-normal">
        {summary}: {document.error ?? 'unknown error'}
      </TooltipContent>
    </Tooltip>
  )
}

export function StatusChip({ document }: { document: StatusDocument }) {
  switch (document.status) {
    case 'ready':
      return <StatusBadge tone="success">Ready</StatusBadge>
    case 'processing':
      return <StatusBadge tone="running">{pipelineSummary(pipelineStages(document))}</StatusBadge>
    case 'failed':
      return <FailedChip document={document} />
    case 'uploaded':
    case 'queued':
      return <StatusBadge tone="pending">Queued</StatusBadge>
  }
}
