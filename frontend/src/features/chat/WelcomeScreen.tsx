import { Database, FileSearch, MessageSquare, Sparkles, Wrench, type LucideIcon } from 'lucide-react'

import { suggestedPrompts, type PromptTone, type SuggestedPrompt } from '@/features/chat/suggestedPrompts'
import { useDocuments } from '@/features/documents/queries'
import { cn } from '@/lib/utils'

const TONE_ICON: Record<PromptTone, { icon: LucideIcon; className: string }> = {
  chat: { icon: MessageSquare, className: 'text-route-chat' },
  documents: { icon: FileSearch, className: 'text-route-documents' },
  data: { icon: Database, className: 'text-route-data' },
  tool: { icon: Wrench, className: 'text-route-tool' },
}

function PromptCard({ suggestion, onPick }: { suggestion: SuggestedPrompt; onPick: (prompt: string) => void }) {
  const { icon: Icon, className } = TONE_ICON[suggestion.tone]
  return (
    <li>
      <button
        type="button"
        onClick={() => onPick(suggestion.prompt)}
        className="glass group grid h-full w-full gap-1 rounded-xl px-3.5 py-3 text-left transition-colors hover:border-violet-soft/50 hover:bg-white/[0.06] focus-visible:outline-2"
      >
        <span className="flex min-w-0 items-center gap-2 text-sm font-medium text-foreground">
          <Icon className={cn('size-4 shrink-0', className)} aria-hidden="true" />
          <span className="truncate">{suggestion.label}</span>
        </span>
        <span className="line-clamp-2 text-xs text-muted-foreground">{suggestion.prompt}</span>
      </button>
    </li>
  )
}

export function WelcomeScreen({ onPick }: { onPick: (prompt: string) => void }) {
  const { data: documents, isLoading } = useDocuments()
  const suggestions = suggestedPrompts(documents ?? [])
  return (
    <div className="flex h-full flex-col items-center justify-center gap-6 py-6 text-center">
      <div className="grid justify-items-center gap-3">
        <div className="aurora-gradient flex size-12 items-center justify-center rounded-2xl text-white shadow-halo">
          <Sparkles className="size-6" aria-hidden="true" />
        </div>
        <h1 className="font-heading text-2xl font-semibold text-foreground">
          Ask <span className="aurora-text-gradient">anything</span>
        </h1>
        <p className="max-w-md text-sm text-muted-foreground">
          GenWorxBot plans each answer: it reads your documents, queries your tables or calls a tool, and shows every
          step in the trace panel.
        </p>
      </div>
      {!isLoading && (
        <ul aria-label="Suggested questions" className="grid w-full max-w-2xl gap-2 sm:grid-cols-2">
          {suggestions.map((suggestion) => (
            <PromptCard key={suggestion.label} suggestion={suggestion} onPick={onPick} />
          ))}
        </ul>
      )}
    </div>
  )
}
