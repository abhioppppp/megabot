import type { DocumentItem } from '@/features/documents/documentsApi'

export interface SuggestedPrompt {
  label: string
  prompt: string
}

export interface LibrarySummary {
  ready: number
  pending: number
}

const PROSE_STORES: ReadonlySet<string> = new Set(['vector', 'both'])
const TABLE_STORES: ReadonlySet<string> = new Set(['sql', 'both'])
const PENDING_STATUSES: ReadonlySet<string> = new Set(['uploaded', 'queued', 'processing'])
const MAX_SUGGESTIONS = 3
export const MAX_LABEL_NAME_LENGTH = 48

function readyNewestFirst(documents: readonly DocumentItem[]): DocumentItem[] {
  return documents
    .filter((document) => document.status === 'ready')
    .sort((left, right) => right.created_at.localeCompare(left.created_at))
}

export function displayName(filename: string): string {
  const dot = filename.lastIndexOf('.')
  return dot > 0 ? filename.slice(0, dot) : filename
}

export function shortenMiddle(text: string, maxLength: number = MAX_LABEL_NAME_LENGTH): string {
  if (text.length <= maxLength) {
    return text
  }
  const kept = maxLength - 1
  const head = Math.ceil(kept / 2)
  const tail = kept - head
  return `${text.slice(0, head)}…${text.slice(text.length - tail)}`
}

function uniqueNames(documents: readonly DocumentItem[], stores: ReadonlySet<string>): string[] {
  const names = documents.filter((document) => stores.has(document.store)).map((document) => displayName(document.filename))
  return [...new Set(names)]
}

export function summarizeLibrary(documents: readonly DocumentItem[]): LibrarySummary {
  return {
    ready: documents.filter((document) => document.status === 'ready').length,
    pending: documents.filter((document) => PENDING_STATUSES.has(document.status)).length,
  }
}

function suggestion(template: (name: string) => string, name: string): SuggestedPrompt {
  return { label: template(shortenMiddle(name)), prompt: template(name) }
}

const summarize = (name: string): string => `Summarize ${name} in five bullet points.`
const mainTopics = (name: string): string => `What are the main topics in ${name}?`
const describeTable = (name: string): string => `How many rows are in ${name}, and what columns does it have?`
const firstRows = (name: string): string => `Show the first 5 rows of ${name}.`

function candidateSuggestions(proseNames: readonly string[], tableNames: readonly string[]): SuggestedPrompt[] {
  const [newestProse, secondProse] = proseNames
  const [newestTable, secondTable] = tableNames
  const candidates: SuggestedPrompt[] = []
  if (newestProse !== undefined) {
    candidates.push(suggestion(summarize, newestProse))
  }
  if (newestTable !== undefined) {
    candidates.push(suggestion(describeTable, newestTable))
  }
  if (secondProse !== undefined) {
    candidates.push(suggestion(mainTopics, secondProse))
  }
  if (secondTable !== undefined) {
    candidates.push(suggestion(describeTable, secondTable))
  }
  if (newestTable !== undefined) {
    candidates.push(suggestion(firstRows, newestTable))
  }
  if (newestProse !== undefined) {
    candidates.push(suggestion(mainTopics, newestProse))
  }
  return candidates
}

export function suggestedPrompts(documents: readonly DocumentItem[]): SuggestedPrompt[] {
  const ready = readyNewestFirst(documents)
  const candidates = candidateSuggestions(uniqueNames(ready, PROSE_STORES), uniqueNames(ready, TABLE_STORES))
  const seen = new Set<string>()
  return candidates
    .filter((candidate) => {
      if (seen.has(candidate.prompt)) {
        return false
      }
      seen.add(candidate.prompt)
      return true
    })
    .slice(0, MAX_SUGGESTIONS)
}
