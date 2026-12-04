import { ApiError, apiUrl, buildHeaders, handleUnauthorized, readErrorMessage } from '@/lib/api'

export interface SseMessage {
  event: string
  data: string
  id: string | null
}

const DEFAULT_EVENT_NAME = 'message'

interface PendingEvent {
  event: string
  dataLines: string[]
  id: string | null
}

function emptyPendingEvent(): PendingEvent {
  return { event: DEFAULT_EVENT_NAME, dataLines: [], id: null }
}

interface SplitLines {
  lines: string[]
  rest: string
}

export function splitCompleteLines(buffer: string): SplitLines {
  const lines: string[] = []
  let lineStart = 0
  let index = 0
  while (index < buffer.length) {
    const character = buffer[index]
    if (character === '\n') {
      lines.push(buffer.slice(lineStart, index))
      lineStart = index + 1
    } else if (character === '\r') {
      if (index + 1 === buffer.length) {
        break
      }
      lines.push(buffer.slice(lineStart, index))
      lineStart = buffer[index + 1] === '\n' ? index + 2 : index + 1
      index = lineStart - 1
    }
    index += 1
  }
  return { lines, rest: buffer.slice(lineStart) }
}

function readField(line: string): [string, string] {
  const colon = line.indexOf(':')
  if (colon === -1) {
    return [line, '']
  }
  const value = line.slice(colon + 1)
  return [line.slice(0, colon), value.startsWith(' ') ? value.slice(1) : value]
}

function applyLine(pending: PendingEvent, line: string): void {
  if (line.startsWith(':')) {
    return
  }
  const [field, value] = readField(line)
  if (field === 'data') {
    pending.dataLines.push(value)
  } else if (field === 'event') {
    pending.event = value || DEFAULT_EVENT_NAME
  } else if (field === 'id') {
    pending.id = value
  }
}

function completeEvent(pending: PendingEvent): SseMessage | null {
  if (pending.dataLines.length === 0) {
    return null
  }
  return { event: pending.event, data: pending.dataLines.join('\n'), id: pending.id }
}

export async function* parseSseStream(
  stream: ReadableStream<Uint8Array>,
): AsyncGenerator<SseMessage> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let pending = emptyPendingEvent()
  try {
    while (true) {
      const { done, value } = await reader.read()
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true })
      if (done && buffer.endsWith('\r')) {
        buffer += '\n'
      }
      const { lines, rest } = splitCompleteLines(buffer)
      buffer = rest
      for (const line of lines) {
        if (line !== '') {
          applyLine(pending, line)
          continue
        }
        const message = completeEvent(pending)
        pending = emptyPendingEvent()
        if (message !== null) {
          yield message
        }
      }
      if (done) {
        return
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}

export async function* postEventStream(
  path: string,
  body: unknown,
  signal: AbortSignal,
): AsyncGenerator<SseMessage> {
  const headers = buildHeaders(true)
  headers.set('Accept', 'text/event-stream')
  const response = await fetch(`${apiUrl}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal,
  })
  handleUnauthorized(response)
  if (!response.ok) {
    const fallback = `POST ${path} failed with ${response.status}`
    throw new ApiError(response.status, await readErrorMessage(response, fallback))
  }
  if (response.body === null) {
    throw new ApiError(response.status, 'The server sent an empty stream')
  }
  yield* parseSseStream(response.body)
}
