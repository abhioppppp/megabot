import { MotionProvider } from '@/components/kit/MotionProvider'
import { BadgesSection, ButtonsSection, KbdSection } from '@/features/ui-kit/ActionSections'
import { MotionSection, StatesSection, SurfacesSection, ToastsSection } from '@/features/ui-kit/FeedbackSections'
import { FieldsSection, LayoutSection } from '@/features/ui-kit/FormSections'
import { OverlaysSection } from '@/features/ui-kit/OverlaySections'

const SECTIONS = [
  ['buttons', 'Buttons'],
  ['badges', 'Badges'],
  ['kbd', 'Keyboard'],
  ['fields', 'Fields'],
  ['layout', 'Tabs'],
  ['overlays', 'Overlays'],
  ['surfaces', 'Surfaces'],
  ['states', 'States'],
  ['toasts', 'Toasts'],
  ['motion', 'Motion'],
] as const

export function UiKitPage() {
  return (
    <MotionProvider>
      <div className="relative z-10 h-full overflow-y-auto">
        <div className="mx-auto grid w-full max-w-6xl gap-6 px-6 py-8">
          <header className="grid gap-2">
            <h1 className="aurora-text-gradient text-2xl font-semibold">GenWorxBot UI kit</h1>
            <p className="text-sm text-muted-foreground">Every shared component in every state. This page is not linked from the app.</p>
            <nav aria-label="Sections" className="flex flex-wrap gap-1.5">
              {SECTIONS.map(([id, label]) => (
                <a key={id} href={`#${id}`} className="rounded-full border border-glass-border px-2.5 py-1 text-xs text-muted-foreground hover:text-foreground">
                  {label}
                </a>
              ))}
            </nav>
          </header>
          <ButtonsSection />
          <BadgesSection />
          <KbdSection />
          <FieldsSection />
          <LayoutSection />
          <OverlaysSection />
          <SurfacesSection />
          <StatesSection />
          <ToastsSection />
          <MotionSection />
        </div>
      </div>
    </MotionProvider>
  )
}

export default UiKitPage
