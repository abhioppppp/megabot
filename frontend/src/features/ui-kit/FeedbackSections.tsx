import { AnimatePresence } from 'motion/react'
import { MessagesSquare } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { Button } from '@/components/kit/Button'
import { RecoveryScreen } from '@/components/RecoveryScreen'
import { Reveal } from '@/components/kit/Reveal'
import { SkeletonList, SkeletonTable, SkeletonText } from '@/components/kit/Skeleton'
import { Spinner } from '@/components/kit/Spinner'
import { EmptyState, ErrorState } from '@/components/kit/States'
import { Surface, SurfaceDescription, SurfaceHeader, SurfaceTitle } from '@/components/kit/Surface'
import { KitSection } from '@/features/ui-kit/StateGrid'

export function SurfacesSection() {
  return (
    <KitSection id="surfaces" title="Surfaces">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {(['glass', 'strong', 'trace', 'popover', 'plain'] as const).map((tone) => (
          <Surface key={tone} tone={tone}>
            <SurfaceHeader>
              <SurfaceTitle>{tone}</SurfaceTitle>
            </SurfaceHeader>
            <SurfaceDescription>Surface tone used for {tone === 'trace' ? 'the trace panel' : 'cards and panels'}.</SurfaceDescription>
          </Surface>
        ))}
        <Surface interactive tabIndex={0} data-force-state="hover">
          <SurfaceTitle>interactive (hover)</SurfaceTitle>
          <SurfaceDescription>Lifts on hover.</SurfaceDescription>
        </Surface>
      </div>
    </KitSection>
  )
}

export function StatesSection() {
  const [retrying, setRetrying] = useState(false)
  function retry() {
    setRetrying(true)
    window.setTimeout(() => setRetrying(false), 1200)
  }
  return (
    <KitSection id="states" title="Empty, error and loading states">
      <div className="grid gap-3 lg:grid-cols-2">
        <Surface padding="none">
          <EmptyState
            icon={MessagesSquare}
            title="No chats yet"
            description="Start a chat and it will show up here."
            action={<Button variant="primary" size="sm">New chat</Button>}
          />
        </Surface>
        <div className="grid content-start gap-3">
          <ErrorState message="No model could answer right now. Every free model is rate limited." onRetry={retry} retrying={retrying} />
          <ErrorState title="Quota used up" message="The daily OpenRouter quota resets at 00:00 UTC." compact />
        </div>
        <Surface className="grid gap-4">
          <SurfaceTitle>Skeleton text and list</SurfaceTitle>
          <SkeletonText lines={3} />
          <SkeletonList rows={3} />
        </Surface>
        <Surface className="grid gap-4">
          <SurfaceTitle>Skeleton table</SurfaceTitle>
          <SkeletonTable rows={3} columns={4} />
          <Spinner label="Loading" />
        </Surface>
        <Surface padding="none" tone="plain" className="lg:col-span-2">
          <RecoveryScreen
            variant="region"
            error={new Error("Cannot read properties of undefined (reading 'title')")}
            onRetry={() => toast.info('Retried the failed page')}
          />
        </Surface>
      </div>
    </KitSection>
  )
}

export function ToastsSection() {
  return (
    <KitSection id="toasts" title="Toasts" description="Announced politely to screen readers.">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => toast.success('Document uploaded', { description: 'handbook.pdf is being indexed.' })}>
          Success
        </Button>
        <Button size="sm" onClick={() => toast.error('Upload failed', { description: 'The file is larger than 25 MB.' })}>
          Error
        </Button>
        <Button size="sm" onClick={() => toast.warning('5 requests left today', { description: 'Manual modes skip the planner and save one request per question.' })}>
          Quota warning
        </Button>
        <Button size="sm" onClick={() => toast.info('Answered from cache', { description: 'No requests were used.' })}>
          Info
        </Button>
      </div>
    </KitSection>
  )
}

export function MotionSection() {
  const [shown, setShown] = useState(true)
  return (
    <KitSection id="motion" title="Motion" description="150 ms, 250 ms and 500 ms on one easing curve. Reduced motion turns movement into a fade and stops every loop.">
      <Button size="sm" variant="outline" className="w-fit" onClick={() => setShown(!shown)}>
        {shown ? 'Hide' : 'Show'} cards
      </Button>
      <div className="grid min-h-24 gap-3 sm:grid-cols-3">
        <AnimatePresence>
          {shown
            ? (['fast', 'base', 'slow'] as const).map((speed) => (
                <Reveal key={speed} speed={speed} className="glass rounded-xl p-4 text-xs text-muted-foreground">
                  {speed}
                </Reveal>
              ))
            : null}
        </AnimatePresence>
      </div>
      <div className="flex items-center gap-4 text-xs text-muted-foreground">
        <span className="shimmer-track h-1.5 w-40 rounded-full" aria-hidden="true" />
        <span className="relative inline-flex size-3 rounded-full bg-primary text-primary">
          <span className="pulse-ring" />
        </span>
        looping animations stop under reduced motion
      </div>
    </KitSection>
  )
}
