import type { ReactNode } from 'react'

import { Facts, StepCardFrame } from '@/features/trace/cards/StepCardFrame'
import { describeValue } from '@/features/trace/format'
import type { TraceStep } from '@/features/trace/traceSteps'
import { nodeTone } from '@/features/trace/tones'

const SCRUB_LABELS: Record<string, string> = { card: 'card numbers', email: 'emails', phone: 'phone numbers' }

function details(step: TraceStep): Record<string, unknown> {
  return { ...step.input, ...step.output }
}

function textList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []
}

function ClaimList({ claims }: { claims: string[] }) {
  if (claims.length === 0) {
    return null
  }
  return (
    <ul className="grid list-disc gap-0.5 pl-4 text-[0.7rem] text-foreground/85">
      {claims.map((claim) => (
        <li key={claim}>{claim}</li>
      ))}
    </ul>
  )
}

function CardBody({ facts, children }: { facts: [string, ReactNode][]; children?: ReactNode }) {
  return (
    <div className="grid gap-2">
      <Facts items={facts} />
      {children}
    </div>
  )
}

function percent(value: unknown): string {
  return typeof value === 'number' ? `${Math.round(value * 100)}%` : '—'
}

export function CacheCard({ step }: { step: TraceStep }) {
  const data = details(step)
  const hit = step.node === 'cache_hit'
  const semantic = data.match === 'semantic'
  const summary = hit
    ? `${semantic ? 'Similar question' : 'Same question'} answered before · ${describeValue(data.requests_saved)} requests saved`
    : 'No stored answer, running the full pipeline'
  const facts: [string, ReactNode][] = hit
    ? [
        ['Match', semantic ? `semantic (${percent(data.similarity)} similar)` : 'exact'],
        ['Cached question', describeValue(data.cached_question)],
        ['Route', describeValue(data.route)],
        ['Requests spent now', '0'],
      ]
    : [
        ['Semantic lookup', data.semantic === true ? 'on' : 'off'],
        ['Mode', describeValue(data.mode)],
      ]
  return (
    <StepCardFrame
      title={hit ? 'Cache hit' : 'Cache miss'}
      tone="synthesis"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={summary}
      defaultExpanded={hit}
    >
      <CardBody facts={facts} />
    </StepCardFrame>
  )
}

function verdictSummary(data: Record<string, unknown>): string {
  if (typeof data.skipped === 'string') return data.skipped
  if (data.kind === 'rules') return `SQL result flagged: ${describeValue(data.problem)}`
  if (data.grounded === true) return 'Every statement is supported by the cited passages'
  if (data.grounded === false) return 'Some statements are not supported by the passages'
  return 'Checking the answer against its sources'
}

export function CriticVerdictCard({ step }: { step: TraceStep }) {
  const data = details(step)
  const rules = data.kind === 'rules'
  const facts: [string, ReactNode][] = [
    ['Check', rules ? 'rules on the SQL result' : 'LLM review of cited passages'],
    ['Attempt', describeValue(data.attempt)],
    ['Grounded', describeValue(data.grounded)],
  ]
  if (!rules) facts.push(['Sources checked', describeValue(data.sources)])
  return (
    <StepCardFrame
      title="Critic verdict"
      tone={nodeTone(step.parent ?? 'rag_node')}
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={verdictSummary(data)}
      defaultExpanded={data.grounded === false}
    >
      <CardBody facts={facts}>
        <ClaimList claims={textList(data.unsupported_claims)} />
      </CardBody>
    </StepCardFrame>
  )
}

const STRATEGY_TEXT: Record<string, string> = {
  stricter_prompt: 'regenerate with a stricter prompt',
  deeper_retrieval: 'search deeper, then regenerate',
  sql_repair: 'repair the query once',
}

export function CriticRetryCard({ step }: { step: TraceStep }) {
  const data = details(step)
  const strategy = typeof data.strategy === 'string' ? data.strategy : ''
  const kept = data.kept_original === true
  const facts: [string, ReactNode][] = [
    ['Retry', describeValue(data.attempt)],
    ['Strategy', STRATEGY_TEXT[strategy] ?? describeValue(strategy)],
  ]
  if ('sources' in data) facts.push(['Sources used', describeValue(data.sources)])
  if ('kept_original' in data) facts.push(['Result', kept ? 'kept the first query' : 'used the repaired query'])
  return (
    <StepCardFrame
      title="Critic retry"
      tone={nodeTone(step.parent ?? 'rag_node')}
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={STRATEGY_TEXT[strategy] ?? 'retrying'}
    >
      <CardBody facts={facts}>
        <ClaimList claims={textList(data.unsupported_claims)} />
      </CardBody>
    </StepCardFrame>
  )
}

function scrubbedEntries(value: unknown): [string, number][] {
  if (value === null || typeof value !== 'object') return []
  return Object.entries(value as Record<string, unknown>).flatMap(([kind, count]) =>
    typeof count === 'number' && count > 0 ? [[kind, count] as [string, number]] : [],
  )
}

export function GuardCard({ step }: { step: TraceStep }) {
  const data = details(step)
  const blocked = data.blocked === true
  const scrubbed = scrubbedEntries(data.scrubbed)
  const scrubText = scrubbed.map(([kind, count]) => `${count} ${SCRUB_LABELS[kind] ?? kind}`).join(', ')
  const summary = blocked ? 'Reply withheld: it repeated internal instructions' : `Removed ${scrubText}`
  const facts: [string, ReactNode][] = [
    ['Blocked', blocked ? 'yes' : 'no'],
    ...scrubbed.map(([kind, count]): [string, ReactNode] => [`Scrubbed ${SCRUB_LABELS[kind] ?? kind}`, String(count)]),
  ]
  return (
    <StepCardFrame
      title="Output guard"
      tone="synthesis"
      status={blocked ? 'error' : step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={summary}
      defaultExpanded
    >
      <CardBody facts={facts} />
    </StepCardFrame>
  )
}

export function MemoryCard({ step }: { step: TraceStep }) {
  const data = details(step)
  const skipped = typeof data.skipped === 'string' ? data.skipped : null
  return (
    <StepCardFrame
      title="Summary memory"
      tone="chat"
      status={step.status}
      at={step.startedAt}
      durationMs={step.durationMs}
      summary={skipped ?? `Summarized ${describeValue(data.messages)} older messages`}
    >
      <CardBody
        facts={[
          ['Messages summarized', describeValue(data.messages)],
          ['Merged with earlier summary', data.had_summary === true ? 'yes' : 'no'],
          ['Covers messages up to', describeValue(data.summarized_until)],
          ['Summary length', `${describeValue(data.characters)} characters`],
        ]}
      />
    </StepCardFrame>
  )
}
