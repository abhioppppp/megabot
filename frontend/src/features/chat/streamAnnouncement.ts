import type { StreamStatus } from '@/stores/chatStreamStore'

export const ANNOUNCED_CHARACTERS = 600

const MARKDOWN_NOISE = /[`*_>#|]+|\[(\d+)\]|\]\([^)]*\)|\[/g
const WHITESPACE = /\s+/g
const SPACE_BEFORE_PUNCTUATION = /\s+([.,;:!?])/g

export function plainText(markdown: string): string {
  return markdown.replace(MARKDOWN_NOISE, ' ').replace(WHITESPACE, ' ').replace(SPACE_BEFORE_PUNCTUATION, '$1').trim()
}

export function streamAnnouncement(status: StreamStatus, answer: string, hasError: boolean): string {
  if (hasError) {
    return ''
  }
  if (status === 'streaming') {
    return 'Writing the answer.'
  }
  if (status !== 'finished') {
    return ''
  }
  const text = plainText(answer)
  if (text === '') {
    return 'The answer is ready.'
  }
  const clipped = text.length > ANNOUNCED_CHARACTERS ? `${text.slice(0, ANNOUNCED_CHARACTERS)}…` : text
  return `Answer ready. ${clipped}`
}
