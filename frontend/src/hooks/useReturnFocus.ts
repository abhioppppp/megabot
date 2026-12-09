import { useRef } from 'react'

type AutoFocusHandler = (event: Event) => void

interface ReturnFocusHandlers {
  onOpenAutoFocus: AutoFocusHandler
  onCloseAutoFocus: AutoFocusHandler
}

function focusedElement(): HTMLElement | null {
  return document.activeElement instanceof HTMLElement ? document.activeElement : null
}

function focusMovedOutsideDialogs(active: HTMLElement | null): boolean {
  return active !== null && active !== document.body && active.closest('[role="dialog"], [role="alertdialog"]') === null
}

export function useReturnFocus(handlers: Partial<ReturnFocusHandlers> = {}): ReturnFocusHandlers {
  const returnTarget = useRef<HTMLElement | null>(null)
  return {
    onOpenAutoFocus: (event) => {
      returnTarget.current = focusedElement()
      handlers.onOpenAutoFocus?.(event)
    },
    onCloseAutoFocus: (event) => {
      handlers.onCloseAutoFocus?.(event)
      const target = returnTarget.current
      returnTarget.current = null
      if (event.defaultPrevented || target === null || !target.isConnected || focusMovedOutsideDialogs(focusedElement())) {
        return
      }
      event.preventDefault()
      target.focus()
    },
  }
}
