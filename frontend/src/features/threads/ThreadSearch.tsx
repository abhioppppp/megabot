import { Search, X } from 'lucide-react'
import { useEffect, useRef, type KeyboardEvent, type RefObject } from 'react'

import { IconButton } from '@/components/kit/Button'
import { Shortcut } from '@/components/kit/Shortcut'
import { Input } from '@/components/ui/input'
import { useLayoutStore } from '@/stores/layoutStore'

export const THREAD_SEARCH_INPUT_ID = 'thread-search'

interface ThreadSearchProps {
  value: string
  onChange: (value: string) => void
}

function useRequestedFocus(inputRef: RefObject<HTMLInputElement | null>) {
  const requested = useLayoutStore((state) => state.threadSearchFocusRequested)
  const consume = useLayoutStore((state) => state.consumeThreadSearchFocus)
  useEffect(() => {
    if (!requested) {
      return
    }
    inputRef.current?.focus()
    inputRef.current?.select()
    consume()
  }, [requested, consume, inputRef])
}

export function ThreadSearch({ value, onChange }: ThreadSearchProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  useRequestedFocus(inputRef)

  function clear() {
    onChange('')
    inputRef.current?.focus()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key !== 'Escape') {
      return
    }
    if (value === '') {
      inputRef.current?.blur()
      return
    }
    event.preventDefault()
    event.stopPropagation()
    onChange('')
  }

  return (
    <div className="relative">
      <Search
        className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
        aria-hidden="true"
      />
      <Input
        ref={inputRef}
        id={THREAD_SEARCH_INPUT_ID}
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Search chats"
        aria-label="Search chats"
        aria-keyshortcuts="/"
        autoComplete="off"
        className="peer h-8 border-glass-border bg-white/[0.03] pr-8 pl-8 text-sm [&::-webkit-search-cancel-button]:hidden"
      />
      {value === '' ? (
        <Shortcut
          keys={['/']}
          className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 peer-focus-visible:hidden"
        />
      ) : (
        <IconButton
          label="Clear search"
          icon={<X />}
          size="xs"
          showTooltip={false}
          onClick={clear}
          className="absolute top-1/2 right-1 -translate-y-1/2"
        />
      )}
    </div>
  )
}
