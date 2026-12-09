import type { DocumentItem } from '@/features/documents/documentsApi'

export type LibraryKind = 'empty' | 'documents' | 'tables' | 'both'

export type PromptTone = 'chat' | 'documents' | 'data' | 'tool'

export interface SuggestedPrompt {
  label: string
  prompt: string
  tone: PromptTone
}

const PROSE_STORES: ReadonlySet<string> = new Set(['vector', 'both'])
const TABLE_STORES: ReadonlySet<string> = new Set(['sql', 'both'])

function readyNewestFirst(documents: readonly DocumentItem[]): DocumentItem[] {
  return documents
    .filter((document) => document.status === 'ready')
    .sort((left, right) => right.created_at.localeCompare(left.created_at))
}

export function displayName(filename: string): string {
  const dot = filename.lastIndexOf('.')
  return dot > 0 ? filename.slice(0, dot) : filename
}

function newestName(documents: readonly DocumentItem[], stores: ReadonlySet<string>): string | null {
  const match = documents.find((document) => stores.has(document.store))
  return match === undefined ? null : displayName(match.filename)
}

export function libraryKind(documents: readonly DocumentItem[]): LibraryKind {
  const ready = readyNewestFirst(documents)
  const hasProse = ready.some((document) => PROSE_STORES.has(document.store))
  const hasTable = ready.some((document) => TABLE_STORES.has(document.store))
  if (hasProse && hasTable) {
    return 'both'
  }
  if (hasProse) {
    return 'documents'
  }
  return hasTable ? 'tables' : 'empty'
}

const GENERAL_PROMPTS: readonly SuggestedPrompt[] = [
  { label: 'Explain a concept', prompt: 'Explain how retrieval-augmented generation works, in plain words.', tone: 'chat' },
  { label: 'Draft an email', prompt: 'Draft a short, friendly email asking a colleague to review my report by Friday.', tone: 'chat' },
  { label: 'Make a plan', prompt: 'Give me a five-step plan to learn SQL in a week.', tone: 'chat' },
  { label: 'Calculate', prompt: 'What is 18% of 2,450, and how did you work it out?', tone: 'tool' },
]

function documentPrompts(name: string): SuggestedPrompt[] {
  return [
    { label: `Summarize ${name}`, prompt: `Summarize ${name} in five bullet points.`, tone: 'documents' },
    { label: 'Find key facts', prompt: `What are the most important numbers and dates in ${name}?`, tone: 'documents' },
    { label: 'Ask about risks', prompt: `What does ${name} say about risks or open questions?`, tone: 'documents' },
    { label: 'Explain simply', prompt: `Explain the main idea of ${name} as if I were new to the topic.`, tone: 'documents' },
  ]
}

function tablePrompts(name: string): SuggestedPrompt[] {
  return [
    { label: `Describe ${name}`, prompt: `What columns does ${name} have, and what does each one mean?`, tone: 'data' },
    { label: 'Top rows', prompt: `Show the top 5 rows of ${name} by its largest numeric column.`, tone: 'data' },
    { label: 'Totals by group', prompt: `Give me totals grouped by the main category in ${name}.`, tone: 'data' },
    { label: 'Chart a trend', prompt: `Chart how the values in ${name} change over time.`, tone: 'tool' },
  ]
}

function combinedPrompts(documentName: string, tableName: string): SuggestedPrompt[] {
  const [summarize, keyFacts] = documentPrompts(documentName)
  const [describe] = tablePrompts(tableName)
  const compare: SuggestedPrompt =
    documentName === tableName
      ? { label: 'Text and numbers', prompt: `Do the numbers in ${tableName} back up what its text says?`, tone: 'documents' }
      : { label: 'Compare sources', prompt: `Compare what ${documentName} says with the numbers in ${tableName}.`, tone: 'documents' }
  return [summarize, describe, compare, keyFacts].filter((prompt): prompt is SuggestedPrompt => prompt !== undefined)
}

export function suggestedPrompts(documents: readonly DocumentItem[]): SuggestedPrompt[] {
  const ready = readyNewestFirst(documents)
  const documentName = newestName(ready, PROSE_STORES)
  const tableName = newestName(ready, TABLE_STORES)
  if (documentName !== null && tableName !== null) {
    return combinedPrompts(documentName, tableName)
  }
  if (documentName !== null) {
    return documentPrompts(documentName)
  }
  if (tableName !== null) {
    return tablePrompts(tableName)
  }
  return [...GENERAL_PROMPTS]
}
