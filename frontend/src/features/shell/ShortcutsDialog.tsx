import { Shortcut } from '@/components/kit/Shortcut'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { shortcutSections, type ShortcutSection } from '@/features/shell/shortcutCatalog'
import { useLayoutStore } from '@/stores/layoutStore'

const SECTIONS = shortcutSections()

function ShortcutSectionList({ section }: { section: ShortcutSection }) {
  const headingId = `shortcuts-${section.group.toLowerCase().replace(/\s+/g, '-')}`
  return (
    <section aria-labelledby={headingId} className="grid content-start gap-1">
      <h3 id={headingId} className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
        {section.group}
      </h3>
      <dl className="grid gap-0.5">
        {section.shortcuts.map((shortcut) => (
          <div key={shortcut.id} className="flex items-center justify-between gap-4 rounded-md px-1 py-1.5 text-sm">
            <dt className="text-foreground/90">{shortcut.description}</dt>
            <dd className="shrink-0">
              <Shortcut keys={shortcut.keys} />
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

export function ShortcutsDialog() {
  const open = useLayoutStore((state) => state.shortcutsOpen)
  const setOpen = useLayoutStore((state) => state.setShortcutsOpen)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="glass-strong max-h-[85dvh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="font-heading">Keyboard shortcuts</DialogTitle>
          <DialogDescription>Press ? anywhere outside a text field to open this list.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-x-8 gap-y-5 sm:grid-cols-2">
          {SECTIONS.map((section) => (
            <ShortcutSectionList key={section.group} section={section} />
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}
