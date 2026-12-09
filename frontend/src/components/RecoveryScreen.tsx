import { Home, RefreshCw, RotateCcw, TriangleAlert } from 'lucide-react'

import { Button } from '@/components/kit/Button'
import { Surface } from '@/components/kit/Surface'
import { cn } from '@/lib/utils'

interface RecoveryScreenProps {
  error: Error
  variant: 'page' | 'region'
  onRetry: () => void
}

export function RecoveryScreen({ error, variant, onRetry }: RecoveryScreenProps) {
  const Heading = variant === 'page' ? 'h1' : 'h2'
  return (
    <div
      className={cn(
        'grid place-items-center p-6',
        variant === 'page' ? 'min-h-dvh' : 'h-full min-h-[320px]',
      )}
    >
      <Surface tone="strong" padding="lg" role="alert" className="grid w-full max-w-md gap-5 text-center">
        <div className="mx-auto grid size-12 place-items-center rounded-2xl border border-destructive/30 bg-destructive/10 text-destructive">
          <TriangleAlert className="size-6" aria-hidden="true" />
        </div>
        <div className="grid gap-1.5">
          <Heading className="font-heading text-lg font-semibold">Something went wrong</Heading>
          <p className="text-sm text-muted-foreground">
            {variant === 'page'
              ? 'The app hit an unexpected error. Your chats and documents are safe.'
              : 'This page hit an unexpected error. The rest of the app still works, and your data is safe.'}
          </p>
        </div>
        <div className="flex flex-wrap justify-center gap-2">
          <Button variant="primary" onClick={onRetry}>
            <RotateCcw aria-hidden="true" />
            Try again
          </Button>
          <Button variant="outline" onClick={() => window.location.reload()}>
            <RefreshCw aria-hidden="true" />
            Reload page
          </Button>
          <Button variant="ghost" asChild>
            <a href="/">
              <Home aria-hidden="true" />
              Go to chats
            </a>
          </Button>
        </div>
        <details className="rounded-lg border border-glass-border bg-black/20 px-3 py-2 text-left text-xs text-muted-foreground">
          <summary className="cursor-pointer select-none">Technical details</summary>
          <pre className="mt-2 font-mono break-words whitespace-pre-wrap text-foreground/80">{error.message || error.name}</pre>
        </details>
      </Surface>
    </div>
  )
}
