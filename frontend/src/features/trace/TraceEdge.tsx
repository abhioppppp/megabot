import { BaseEdge, getBezierPath, type Edge, type EdgeProps } from '@xyflow/react'

import type { GraphEdgeState } from '@/features/trace/traceGraph'

export type TraceFlowEdge = Edge<{ state: GraphEdgeState; reducedMotion: boolean }, 'trace'>

const EDGE_STYLE: Record<GraphEdgeState, { stroke: string; strokeWidth: number; strokeDasharray?: string }> = {
  idle: { stroke: 'var(--trace-edge-idle)', strokeWidth: 1.25, strokeDasharray: '3 4' },
  taken: { stroke: 'var(--aurora-violet-soft)', strokeWidth: 2 },
  active: { stroke: 'var(--aurora-amber)', strokeWidth: 2 },
}

export function TraceEdge(props: EdgeProps<TraceFlowEdge>) {
  const { id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data } = props
  const [path] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })
  const state = data?.state ?? 'idle'
  const showDot = state !== 'idle' && data?.reducedMotion !== true
  return (
    <>
      <BaseEdge id={id} path={path} style={EDGE_STYLE[state]} />
      {showDot && (
        <circle r={state === 'active' ? 3.5 : 2.5} fill={EDGE_STYLE[state].stroke}>
          <animateMotion dur={state === 'active' ? '1s' : '2.4s'} repeatCount="indefinite" path={path} />
        </circle>
      )}
    </>
  )
}
