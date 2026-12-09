export const VIRTUALIZE_AFTER = 200

export function shouldVirtualize(count: number): boolean {
  return count > VIRTUALIZE_AFTER
}
