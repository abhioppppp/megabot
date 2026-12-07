import { Database, FileSearch, MessageSquare, Sparkles, Wrench, type LucideIcon } from 'lucide-react'
import { useRef, type KeyboardEvent } from 'react'
import { useShallow } from 'zustand/react/shallow'

import { cn } from '@/lib/utils'
import { useChatOptionsStore, type ChatMode } from '@/stores/chatOptionsStore'

interface ModeOption {
  value: ChatMode
  label: string
  hint: string
  icon: LucideIcon
  tone: string
}

const MODE_OPTIONS: readonly ModeOption[] = [
  { value: 'auto', label: 'Auto', hint: 'GenWorksBot decides how to answer', icon: Sparkles, tone: 'text-violet-soft' },
  { value: 'chat', label: 'Chat', hint: 'Answer without your files', icon: MessageSquare, tone: 'text-route-chat' },
  { value: 'documents', label: 'Docs', hint: 'Answer from your documents with citations', icon: FileSearch, tone: 'text-route-documents' },
  { value: 'data', label: 'Data', hint: 'Query your tables with SQL', icon: Database, tone: 'text-route-data' },
  { value: 'tools', label: 'Tools', hint: 'Use one of the available tools', icon: Wrench, tone: 'text-route-tool' },
]

function nextIndex(current: number, key: string): number | null {
  if (key === 'ArrowRight' || key === 'ArrowDown') return (current + 1) % MODE_OPTIONS.length
  if (key === 'ArrowLeft' || key === 'ArrowUp') return (current - 1 + MODE_OPTIONS.length) % MODE_OPTIONS.length
  if (key === 'Home') return 0
  if (key === 'End') return MODE_OPTIONS.length - 1
  return null
}

export function ModeSwitch({ disabled }: { disabled: boolean }) {
  const { mode, setMode } = useChatOptionsStore(useShallow((state) => ({ mode: state.mode, setMode: state.setMode })))
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const selectedIndex = Math.max(0, MODE_OPTIONS.findIndex((option) => option.value === mode))

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const target = nextIndex(selectedIndex, event.key)
    if (target === null) {
      return
    }
    const option = MODE_OPTIONS[target]
    if (option === undefined) {
      return
    }
    event.preventDefault()
    setMode(option.value)
    buttons.current[target]?.focus()
  }

  return (
    <div
      role="radiogroup"
      aria-label="Answer mode"
      onKeyDown={handleKeyDown}
      className="glass inline-flex rounded-xl p-0.5"
    >
      {MODE_OPTIONS.map((option, index) => {
        const Icon = option.icon
        const selected = index === selectedIndex
        return (
          <button
            key={option.value}
            ref={(element) => {
              buttons.current[index] = element
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={selected ? 0 : -1}
            title={option.hint}
            disabled={disabled}
            onClick={() => setMode(option.value)}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-[10px] px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50',
              selected ? 'bg-white/10 text-foreground shadow-sm' : 'text-muted-foreground hover:bg-white/5 hover:text-foreground',
            )}
          >
            <Icon className={cn('size-3.5', selected && option.tone)} aria-hidden="true" />
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
