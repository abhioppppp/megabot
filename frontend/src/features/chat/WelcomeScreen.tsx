import { Upload } from 'lucide-react'
import type { ReactNode } from 'react'

import { Button } from '@/components/kit/Button'
import { suggestedPrompts, summarizeLibrary, type LibrarySummary, type SuggestedPrompt } from '@/features/chat/suggestedPrompts'
import { useDocuments } from '@/features/documents/queries'
import { useLayoutStore } from '@/stores/layoutStore'

function fileCount(count: number): string {
  return count === 1 ? '1 file' : `${count} files`
}

function pendingNote(pending: number): string {
  return pending === 1 ? '1 more file is still processing.' : `${pending} more files are still processing.`
}

function Intro({ heading, children }: { heading: string; children: ReactNode }) {
  return (
    <div className="grid max-w-prose gap-1.5 px-4">
      <h1 className="text-xl font-semibold text-foreground">{heading}</h1>
      <div className="text-sm text-muted-foreground">{children}</div>
    </div>
  )
}

function ExampleQuestions({ suggestions, onPick }: { suggestions: SuggestedPrompt[]; onPick: (prompt: string) => void }) {
  return (
    <ul aria-label="Example questions" className="grid divide-y divide-border border-y border-border">
      {suggestions.map((suggestion) => (
        <li key={suggestion.prompt}>
          <button
            type="button"
            title={suggestion.prompt === suggestion.label ? undefined : suggestion.prompt}
            onClick={() => onPick(suggestion.prompt)}
            className="w-full min-w-0 rounded-sm px-4 py-2.5 text-left text-sm break-words text-foreground transition-colors motion-fast hover:bg-accent hover:text-foreground focus-visible:outline-2"
          >
            {suggestion.label}
          </button>
        </li>
      ))}
    </ul>
  )
}

function EmptyLibrary() {
  const openDocuments = useLayoutStore((state) => state.setDocumentsSheetOpen)
  return (
    <>
      <Intro heading="Upload a document or table to start">
        <p>
          PDF, Word, PowerPoint, text and Markdown files become searchable documents. CSV and Excel files become tables you
          can query. You can also ask a general question below.
        </p>
      </Intro>
      <div className="px-4">
        <Button size="sm" onClick={() => openDocuments(true)}>
          <Upload aria-hidden="true" />
          Upload files
        </Button>
      </div>
    </>
  )
}

function ProcessingLibrary({ pending }: { pending: number }) {
  return (
    <Intro heading={`${fileCount(pending)} still processing`}>
      <p>Example questions appear here when they are ready. You can ask a general question in the meantime.</p>
    </Intro>
  )
}

function ReadyLibrary({ summary, suggestions, onPick }: { summary: LibrarySummary; suggestions: SuggestedPrompt[]; onPick: (prompt: string) => void }) {
  return (
    <>
      <Intro heading={`Ask about your ${fileCount(summary.ready)}`}>
        <p>
          Pick an example or write your own question below.
          {summary.pending > 0 ? ` ${pendingNote(summary.pending)}` : ''}
        </p>
      </Intro>
      {suggestions.length > 0 && <ExampleQuestions suggestions={suggestions} onPick={onPick} />}
    </>
  )
}

function WelcomeContent({ onPick }: { onPick: (prompt: string) => void }) {
  const { data: documents, isLoading, isError } = useDocuments()
  if (isLoading) {
    return null
  }
  if (isError || documents === undefined) {
    return (
      <Intro heading="Ask a question">
        <p>Your files could not be loaded, so there are no examples. You can still ask a general question below.</p>
      </Intro>
    )
  }
  const summary = summarizeLibrary(documents)
  if (summary.ready > 0) {
    return <ReadyLibrary summary={summary} suggestions={suggestedPrompts(documents)} onPick={onPick} />
  }
  return summary.pending > 0 ? <ProcessingLibrary pending={summary.pending} /> : <EmptyLibrary />
}

export function WelcomeScreen({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <section aria-label="Start a chat" className="flex flex-1 flex-col justify-end gap-4">
      <WelcomeContent onPick={onPick} />
    </section>
  )
}
