export function formatConfidence(confidence: number | null): string {
  return confidence === null ? '' : `${Math.round(confidence * 100)}%`
}
