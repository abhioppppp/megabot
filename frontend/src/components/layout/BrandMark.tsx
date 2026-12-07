import { Bot } from 'lucide-react'

export function BrandMark() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="aurora-gradient flex size-9 items-center justify-center rounded-xl text-white shadow-[0_0_24px_rgba(124,92,255,0.45)]">
        <Bot className="size-5" aria-hidden="true" />
      </div>
      <span className="font-heading text-lg font-semibold tracking-tight">GenWorksBot</span>
    </div>
  )
}
