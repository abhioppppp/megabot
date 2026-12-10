import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { AlertCircle, Check, CircleSlash, Loader2 } from 'lucide-react'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { formatDuration } from '@/features/trace/format'
import type { GraphNodeState, GraphNodeView } from '@/features/trace/traceGraph'
import { TONE_COLOR } from '@/features/trace/tones'
import { cn } from '@/lib/utils'

export type TraceFlowNode = Node<{ view: GraphNodeView }, 'trace'>

const STATE_TEXT: Record<GraphNodeState, string> = {
  idle: 'waiting',
  running: 'running',
  done: 'done',
  error: 'error',
  skipped: 'skipped',
  not_taken: 'not taken',
}

const STATE_FRAME: Record<GraphNodeState, string> = {
  idle: 'border-trace-border bg-trace-node text-foreground/80',
  running: 'border-current bg-trace-node-active text-foreground',
  done: 'border-green/70 bg-green/[0.07] text-foreground shadow-done',
  error: 'border-destructive/80 bg-destructive/10 text-foreground',
  skipped: 'border-dashed border-tint/25 bg-transparent text-muted-foreground',
  not_taken: 'border-trace-border bg-transparent text-muted-foreground opacity-50',
}

function StateIcon({ state }: { state: GraphNodeState }) {
  if (state === 'running') return <Loader2 className="size-3 animate-spin" aria-hidden="true" />
  if (state === 'done') return <Check className="size-3 text-green" aria-hidden="true" />
  if (state === 'error') return <AlertCircle className="size-3 text-destructive" aria-hidden="true" />
  if (state === 'skipped') return <CircleSlash className="size-3" aria-hidden="true" />
  return null
}

function NodeBody({ view }: { view: GraphNodeView }) {
  const caption = view.state === 'done' || view.state === 'error' ? formatDuration(view.durationMs) : STATE_TEXT[view.state]
  return (
    <div
      className={cn('relative w-[88px] rounded-lg border px-2 py-1.5 font-mono', STATE_FRAME[view.state])}
      style={{ color: view.state === 'running' ? TONE_COLOR[view.tone] : undefined }}
    >
      {view.state === 'running' && <span className="pulse-ring" aria-hidden="true" />}
      <div className="flex items-center gap-1.5">
        <span className="size-1.5 shrink-0 rounded-full" style={{ backgroundColor: TONE_COLOR[view.tone] }} aria-hidden="true" />
        <span className="text-2xs font-semibold text-foreground">{view.label}</span>
        <span className="ml-auto">
          <StateIcon state={view.state} />
        </span>
      </div>
      <div className="mt-0.5 truncate text-3xs text-muted-foreground">{caption}</div>
      {view.detail !== null && <div className="truncate text-3xs text-foreground/80">{view.detail}</div>}
    </div>
  )
}

export function TraceNode({ data }: NodeProps<TraceFlowNode>) {
  const { view } = data
  const handleClass = '!size-1 !min-h-0 !min-w-0 !border-0 !bg-transparent'
  return (
    <>
      <Handle type="target" position={Position.Top} id="top" className={handleClass} isConnectable={false} />
      <Handle type="target" position={Position.Left} id="left" className={handleClass} isConnectable={false} />
      {view.reason !== null ? (
        <Tooltip>
          <TooltipTrigger asChild>
            <div tabIndex={0} aria-label={`${view.label}: ${STATE_TEXT[view.state]}. ${view.reason}`}>
              <NodeBody view={view} />
            </div>
          </TooltipTrigger>
          <TooltipContent className="max-w-xs">{view.reason}</TooltipContent>
        </Tooltip>
      ) : (
        <NodeBody view={view} />
      )}
      <Handle type="source" position={Position.Bottom} id="bottom" className={handleClass} isConnectable={false} />
      <Handle type="source" position={Position.Right} id="right" className={handleClass} isConnectable={false} />
      <Handle type="target" position={Position.Bottom} id="bottom-in" className={handleClass} isConnectable={false} />
    </>
  )
}
