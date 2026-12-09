import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it } from 'vitest'

import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'

afterEach(cleanup)

function StateOpenedSheet() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Open documents
      </button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent>
          <SheetTitle>Documents</SheetTitle>
          <SheetDescription>Uploaded files</SheetDescription>
          <button type="button">Inside</button>
        </SheetContent>
      </Sheet>
    </>
  )
}

describe('useReturnFocus', () => {
  it('returns focus to the opening button when a sheet without a trigger closes', async () => {
    render(<StateOpenedSheet />)
    const opener = screen.getByRole('button', { name: 'Open documents' })
    act(() => opener.focus())
    fireEvent.click(opener)
    const dialog = await screen.findByRole('dialog')
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true))
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(opener))
  })
})
