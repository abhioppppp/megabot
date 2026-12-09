import { Bot } from 'lucide-react'

export function BrandMark() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="aurora-gradient flex size-9 items-center justify-center rounded-xl text-white shadow-halo">
        <Bot className="size-5" aria-hidden="true" />
      </div>
      <span className="font-heading text-lg font-semibold tracking-tight">GenWorxBot</span>
    </div>
  )
}
