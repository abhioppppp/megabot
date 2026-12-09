import { GENWORX_MARK_URL } from '@/lib/brand'

export function BrandMark() {
  return (
    <div className="flex items-center gap-2">
      <img src={GENWORX_MARK_URL} alt="" width={36} height={36} className="size-9 shrink-0" />
      <span className="font-heading text-lg font-semibold tracking-tight">GenWorxBot</span>
    </div>
  )
}
