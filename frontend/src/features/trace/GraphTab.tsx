import { ReactFlow, type NodeTypes, type EdgeTypes } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useMemo } from 'react'

import { TraceEdge, type TraceFlowEdge } from '@/features/trace/TraceEdge'
import { TraceNode, type TraceFlowNode } from '@/features/trace/TraceNode'
import { graphEdgeStates, graphNodeViews, visibleEdges, type GraphNodeId, type GraphNodeView } from '@/features/trace/traceGraph'
import type { RunStatus, TraceStep } from '@/features/trace/traceSteps'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { REDUCED_MOTION_QUERY } from '@/lib/motion'

const POSITIONS: Record<GraphNodeId, { x: number; y: number }> = {
  planner: { x: 150, y: 0 },
  rag_node: { x: 0, y: 120 },
  sql_node: { x: 100, y: 120 },
  tool_node: { x: 200, y: 120 },
  chat_node: { x: 300, y: 120 },
  synthesize: { x: 150, y: 250 },
  cache: { x: 0, y: 0 },
  critic: { x: 0, y: 250 },
  guard: { x: 300, y: 250 },
}

const SIDE_EDGES: ReadonlySet<string> = new Set([
  'rag_node->sql_node',
  'tool_node->chat_node',
  'cache->planner',
  'synthesize->guard',
])
const UNDER_EDGES: ReadonlySet<string> = new Set(['rag_node->chat_node'])

interface EdgeHandles {
  sourceHandle: string
  targetHandle: string
}

function edgeHandles(id: string): EdgeHandles {
  if (UNDER_EDGES.has(id)) return { sourceHandle: 'bottom', targetHandle: 'bottom-in' }
  if (SIDE_EDGES.has(id)) return { sourceHandle: 'right', targetHandle: 'left' }
  return { sourceHandle: 'bottom', targetHandle: 'top' }
}

const NODE_TYPES: NodeTypes = { trace: TraceNode }
const EDGE_TYPES: EdgeTypes = { trace: TraceEdge }

function toNodes(views: GraphNodeView[]): TraceFlowNode[] {
  return views.map((view) => ({ id: view.id, type: 'trace', position: POSITIONS[view.id], data: { view } }))
}

function toEdges(steps: TraceStep[], reducedMotion: boolean): TraceFlowEdge[] {
  const states = graphEdgeStates(steps)
  return visibleEdges(steps).map((spec) => {
    const state = states[spec.id] ?? 'idle'
    return {
      id: spec.id,
      source: spec.source,
      target: spec.target,
      ...edgeHandles(spec.id),
      type: 'trace',
      zIndex: state === 'idle' ? 0 : 1,
      data: { state, reducedMotion },
    }
  })
}

const STATE_WORDS: Record<GraphNodeView['state'], string> = {
  idle: 'waiting',
  running: 'running',
  done: 'done',
  error: 'error',
  skipped: 'skipped',
  not_taken: 'not taken',
}

export function GraphTab({ steps, runStatus }: { steps: TraceStep[]; runStatus: RunStatus }) {
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY)
  const views = useMemo(() => graphNodeViews(steps, runStatus), [steps, runStatus])
  const nodes = useMemo(() => toNodes(views), [views])
  const edges = useMemo(() => toEdges(steps, reducedMotion), [steps, reducedMotion])
  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1" aria-hidden="true">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          fitView
          fitViewOptions={{ padding: 0.22, maxZoom: 1 }}
          maxZoom={1.2}
          nodesDraggable={false}
          nodesConnectable={false}
          nodesFocusable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          panOnDrag={false}
          zoomOnScroll={false}
          zoomOnPinch={false}
          zoomOnDoubleClick={false}
          preventScrolling={false}
          style={{ background: 'transparent' }}
        />
      </div>
      <ul className="sr-only" aria-label="Graph node states">
        {views.map((view) => (
          <li key={view.id}>
            {view.label}: {STATE_WORDS[view.state]}
            {view.reason !== null ? `, ${view.reason}` : ''}
          </li>
        ))}
      </ul>
      <ul className="flex flex-wrap gap-x-3 gap-y-1 border-t border-trace-border px-4 py-2 text-3xs text-muted-foreground">
        <li className="flex items-center gap-1"><span className="size-2 rounded-sm border border-green/70 bg-green/20" aria-hidden="true" />done</li>
        <li className="flex items-center gap-1"><span className="size-2 rounded-sm border border-primary" aria-hidden="true" />running</li>
        <li className="flex items-center gap-1"><span className="size-2 rounded-sm border border-destructive" aria-hidden="true" />error</li>
        <li className="flex items-center gap-1"><span className="size-2 rounded-sm border border-dashed border-tint/40" aria-hidden="true" />skipped</li>
        <li className="flex items-center gap-1"><span className="size-2 rounded-sm border border-trace-border opacity-60" aria-hidden="true" />not taken</li>
      </ul>
    </div>
  )
}
