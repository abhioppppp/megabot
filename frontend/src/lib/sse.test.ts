import { describe, expect, it } from 'vitest'

import { parseSseStream, type SseMessage } from '@/lib/sse'

function streamOf(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(chunk)
      }
      controller.close()
    },
  })
}

function splitAt(bytes: Uint8Array, cuts: number[]): Uint8Array[] {
  const boundaries = [0, ...cuts, bytes.length]
  return boundaries.slice(1).map((end, index) => bytes.slice(boundaries[index], end))
}

async function collect(chunks: Uint8Array[]): Promise<SseMessage[]> {
  const messages: SseMessage[] = []
  for await (const message of parseSseStream(streamOf(chunks))) {
    messages.push(message)
  }
  return messages
}

const encoder = new TextEncoder()

const envelopes = [
  { seq: 1, type: 'token', payload: { text: 'Héllo 👋' } },
  { seq: 2, type: 'token', payload: { text: ' wörld' } },
  { seq: 3, type: 'done', payload: {} },
]

const wireText = envelopes.map((envelope) => `data: ${JSON.stringify(envelope)}\n\n`).join('')
const wireBytes = encoder.encode(wireText)

function payloads(messages: SseMessage[]): unknown[] {
  return messages.map((message) => JSON.parse(message.data))
}

describe('parseSseStream', () => {
  it('parses events delivered in one chunk', async () => {
    expect(payloads(await collect([wireBytes]))).toEqual(envelopes)
  })

  it('parses the same events when split at every byte position', async () => {
    for (let cut = 1; cut < wireBytes.length; cut += 1) {
      expect(payloads(await collect(splitAt(wireBytes, [cut])))).toEqual(envelopes)
    }
  })

  it('parses events delivered one byte at a time, including multi-byte characters', async () => {
    const cuts = Array.from({ length: wireBytes.length - 1 }, (_, index) => index + 1)
    expect(payloads(await collect(splitAt(wireBytes, cuts)))).toEqual(envelopes)
  })

  it('handles CRLF line endings split between chunks', async () => {
    const bytes = encoder.encode('data: one\r\n\r\ndata: two\r\n\r\n')
    for (let cut = 1; cut < bytes.length; cut += 1) {
      const messages = await collect(splitAt(bytes, [cut]))
      expect(messages.map((message) => message.data)).toEqual(['one', 'two'])
    }
  })

  it('joins multi-line data, reads event and id fields, and skips comments', async () => {
    const bytes = encoder.encode(': keep-alive\n\nevent: custom\nid: 7\ndata: first\ndata: second\n\n')
    expect(await collect([bytes])).toEqual([{ event: 'custom', data: 'first\nsecond', id: '7' }])
  })

  it('drops an unterminated event at the end of the stream', async () => {
    const bytes = encoder.encode('data: complete\n\ndata: partial')
    expect((await collect([bytes])).map((message) => message.data)).toEqual(['complete'])
  })
})
