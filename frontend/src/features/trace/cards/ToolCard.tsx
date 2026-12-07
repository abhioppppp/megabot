import { Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import { describeValue } from '@/features/trace/format'
import type { TraceStep } from '@/features/trace/traceSteps'

const PREVIEW_CHARACTERS = 600

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {}
}

function preview(value: unknown): string {
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
  return text.length > PREVIEW_CHARACTERS ? `${text.slice(0, PREVIEW_CHARACTERS)}…` : text
}

function toolNotes(output: Record<string, unknown>): [string, string][] {
  const notes: [string, string][] = []
  if (output.timed_out === true) {
    notes.push(['Status', 'timed out'])
  }
  if (output.truncated === true) {
    notes.push(['Output', 'shortened to fit the size limit'])
  }
  return notes
}

export function ToolCard({ step }: { step: TraceStep }) {
  const requested = asRecord(step.input.tool_call)
  const name = typeof step.output.tool === 'string' ? step.output.tool : typeof requested.tool === 'string' ? requested.tool : null
  const args = asRecord(step.output.args ?? requested.args)
  const noMatch = step.output.no_match === true
  const error = typeof step.output.error === 'string' ? step.output.error : null
  const notes = toolNotes(step.output)
  return (
    <StepCardFrame
      title={name === null ? 'Tool' : `Tool · ${name}`}
      tone="tool"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      defaultExpanded
      summary={noMatch ? `No tool matched: ${describeValue(step.output.reason)}` : error ?? (name === null ? 'choosing a tool' : `called ${name}`)}
    >
      <div className="grid gap-2">
        <Facts
          items={[
            ...(Object.keys(args).length === 0
              ? [['Arguments', 'none'] as [string, string]]
              : Object.entries(args).map(([key, value]): [string, string] => [key, describeValue(value)])),
            ...notes,
          ]}
        />
        {'output' in step.output && (
          <pre className="max-h-48 overflow-auto rounded-md border border-trace-border bg-black/30 p-2 text-[0.68rem] whitespace-pre-wrap text-route-tool">
            {preview(step.output.output)}
          </pre>
        )}
      </div>
    </StepCardFrame>
  )
}
