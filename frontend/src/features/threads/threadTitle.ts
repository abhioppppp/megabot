export const MAX_THREAD_TITLE_LENGTH = 200

export function cleanTitle(title: string): string {
  return title.split(/\s+/).filter(Boolean).join(' ').slice(0, MAX_THREAD_TITLE_LENGTH)
}
