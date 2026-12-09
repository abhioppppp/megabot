const SIZE_UNITS: readonly string[] = ['B', 'KB', 'MB', 'GB']
const BYTES_PER_UNIT = 1024
const UPLOADED_AT_FORMAT = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function formatConfidence(confidence: number | null): string {
  return confidence === null ? '' : `${Math.round(confidence * 100)}%`
}

export function formatBytes(bytes: number): string {
  let value = bytes
  let unitIndex = 0
  while (value >= BYTES_PER_UNIT && unitIndex < SIZE_UNITS.length - 1) {
    value /= BYTES_PER_UNIT
    unitIndex += 1
  }
  const digits = unitIndex === 0 || value >= 10 ? 0 : 1
  return `${value.toFixed(digits)} ${SIZE_UNITS[unitIndex]}`
}

export function formatUploadedAt(isoDate: string): string {
  const date = new Date(isoDate)
  return Number.isNaN(date.getTime()) ? isoDate : UPLOADED_AT_FORMAT.format(date)
}
