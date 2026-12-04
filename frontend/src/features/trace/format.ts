export function formatClock(milliseconds: number | null): string {
  if (milliseconds === null) {
    return '--:--.---'
  }
  const whole = Math.max(0, Math.round(milliseconds))
  const minutes = Math.floor(whole / 60000)
  const seconds = Math.floor((whole % 60000) / 1000)
  const millis = whole % 1000
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}.${String(millis).padStart(3, '0')}`
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) {
    return '—'
  }
  if (milliseconds < 1000) {
    return `${Math.round(milliseconds)} ms`
  }
  return `${(milliseconds / 1000).toFixed(milliseconds < 10000 ? 2 : 1)} s`
}

export function formatCount(value: number): string {
  return value.toLocaleString('en-US')
}

export function shortRunId(runId: string): string {
  return runId.replace(/-/g, '').slice(0, 8)
}

export function describeValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '—'
  }
  if (typeof value === 'boolean') {
    return value ? 'yes' : 'no'
  }
  if (Array.isArray(value)) {
    return value.every((item) => typeof item === 'string' || typeof item === 'number')
      ? value.join(', ') || 'none'
      : `${value.length} items`
  }
  if (typeof value === 'object') {
    return `${Object.keys(value).length} fields`
  }
  return String(value)
}
