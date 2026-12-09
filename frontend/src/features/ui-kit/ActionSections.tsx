import type { ReactNode } from 'react'
import { ArrowUp, Copy, Database, FileText, MessageSquare, Plus, Sparkles, Trash2, Wrench } from 'lucide-react'

import { RouteBadge, StatusBadge, type StatusTone } from '@/components/kit/Badge'
import type { RouteTone } from '@/components/kit/styles'
import { Button, IconButton } from '@/components/kit/Button'
import { Shortcut } from '@/components/kit/Shortcut'
import { propsFor, type DemoState } from '@/features/ui-kit/demoStates'
import { KitSection, StateGrid } from '@/features/ui-kit/StateGrid'

const BUTTON_VARIANTS = ['primary', 'secondary', 'outline', 'ghost', 'danger', 'link'] as const
const BUTTON_STATES: readonly DemoState[] = ['default', 'hover', 'focus', 'disabled', 'loading']

function demoButton(variant: (typeof BUTTON_VARIANTS)[number], state: DemoState) {
  const { 'aria-invalid': _invalid, ...props } = propsFor(state)
  return (
    <Button variant={variant} size="sm" {...props}>
      {variant === 'primary' ? <Plus aria-hidden="true" /> : null}
      {variant === 'danger' ? 'Delete' : 'New chat'}
    </Button>
  )
}

export function ButtonsSection() {
  return (
    <KitSection id="buttons" title="Buttons" description="Every action in the app uses these variants. Hover and focus are forced here for review.">
      <StateGrid
        rows={BUTTON_VARIANTS.map((variant) => ({
          label: variant,
          states: BUTTON_STATES,
          render: (state: DemoState) => demoButton(variant, state),
        }))}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" size="xs">Extra small</Button>
        <Button variant="primary" size="sm">Small</Button>
        <Button variant="primary" size="md">Medium</Button>
        <Button variant="primary" size="lg">Large</Button>
      </div>
      <StateGrid
        rows={[
          {
            label: 'icon ghost',
            states: BUTTON_STATES,
            render: (state) => {
              const { 'aria-invalid': _invalid, ...props } = propsFor(state)
              return <IconButton label="Copy message" icon={<Copy />} size="sm" {...props} />
            },
          },
          {
            label: 'icon primary',
            states: BUTTON_STATES,
            render: (state) => {
              const { 'aria-invalid': _invalid, ...props } = propsFor(state)
              return <IconButton label="Send message" shortcut={['Enter']} icon={<ArrowUp />} variant="primary" {...props} />
            },
          },
          {
            label: 'icon danger',
            states: BUTTON_STATES,
            render: (state) => {
              const { 'aria-invalid': _invalid, ...props } = propsFor(state)
              return <IconButton label="Delete chat" icon={<Trash2 />} variant="danger" size="sm" {...props} />
            },
          },
        ]}
      />
    </KitSection>
  )
}

const ROUTES: { tone: RouteTone; label: string; icon?: ReactNode }[] = [
  { tone: 'documents', label: 'Documents', icon: <FileText aria-hidden="true" /> },
  { tone: 'data', label: 'Data', icon: <Database aria-hidden="true" /> },
  { tone: 'tool', label: 'Tool', icon: <Wrench aria-hidden="true" /> },
  { tone: 'chat', label: 'Chat', icon: <MessageSquare aria-hidden="true" /> },
  { tone: 'planner', label: 'Planner', icon: <Sparkles aria-hidden="true" /> },
  { tone: 'synthesis', label: 'Synthesis' },
  { tone: 'hybrid', label: 'Hybrid' },
  { tone: 'refused', label: 'Refused' },
]

const STATUSES: { tone: StatusTone; label: string }[] = [
  { tone: 'success', label: 'Ready' },
  { tone: 'running', label: 'Processing' },
  { tone: 'pending', label: 'Queued' },
  { tone: 'warning', label: 'Low quota' },
  { tone: 'error', label: 'Failed' },
  { tone: 'info', label: 'Cached' },
  { tone: 'neutral', label: 'Disabled' },
]

export function BadgesSection() {
  return (
    <KitSection id="badges" title="Badges" description="Route colors match the trace panel. Status badges carry an icon so color is never the only signal.">
      <div className="flex flex-wrap gap-2">
        {ROUTES.map((route) => (
          <RouteBadge key={route.tone} tone={route.tone} icon={route.icon}>
            {route.label}
          </RouteBadge>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        {STATUSES.map((status) => (
          <StatusBadge key={status.tone} tone={status.tone}>
            {status.label}
          </StatusBadge>
        ))}
      </div>
    </KitSection>
  )
}

export function KbdSection() {
  return (
    <KitSection id="kbd" title="Keyboard hints" description="Mod shows as Ctrl on Windows and Linux and as ⌘ on Apple devices.">
      <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">Command palette <Shortcut keys={['Mod', 'K']} /></span>
        <span className="flex items-center gap-2">Toggle trace <Shortcut keys={['Mod', '.']} /></span>
        <span className="flex items-center gap-2">Shortcuts <Shortcut keys={['?']} /></span>
        <span className="flex items-center gap-2">Send <Shortcut keys={['Enter']} /></span>
        <span className="flex items-center gap-2">New line <Shortcut keys={['Shift', 'Enter']} /></span>
      </div>
    </KitSection>
  )
}
